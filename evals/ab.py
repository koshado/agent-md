#!/usr/bin/env python3
"""Compare two versions of agent-md on the replayed changes in tasks/."""
from __future__ import annotations

import argparse
import io
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import tokenize
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TASKS = Path(__file__).resolve().parent / "tasks"
AGENT_MD = TASKS.parents[1]
HOME = Path.home()
CONFIG = Path(os.environ.get("CLAUDE_CONFIG_DIR") or HOME / ".claude")
GEMINI = HOME / ".gemini"
AGY_CLI = GEMINI / "antigravity-cli"
AGY_BIN = shutil.which("agy") or str(GEMINI / "bin" / "agy")
LIVE = (CONFIG / "CLAUDE.md").resolve().parent
WS = LIVE.parent
RULES = ["CLAUDE.md", "agy", "claude", "guides", "shared", "workspaces"]
OWN = ("skills", "agents", "projects")
HIDDEN = [WS, Path("/tmp"), HOME / ".ssh", GEMINI, HOME / ".config/gh", HOME / ".config/Claude",
          *(p for p in sorted(HOME.glob(".claude*")) if p != CONFIG)]
AGY_HIDDEN = [WS, Path("/tmp"), HOME / ".ssh", HOME / ".config/gh", HOME / ".config/Claude",
              *dict.fromkeys([CONFIG, *sorted(HOME.glob(".claude*"))]), GEMINI / "antigravity",
              GEMINI / "antigravity-ide", GEMINI / "antigravity-backup", GEMINI / "logs", GEMINI / "config/projects"]
CACHES = [HOME / ".config/matplotlib", HOME / ".cache/matplotlib"]
SECRETS = ("SSH_AUTH_SOCK", "GH_TOKEN", "GITHUB_TOKEN")
SLOW_AT = {"five_hour": 0.75, "seven_day": 0.85}
STOP_AT = {"five_hour": 0.88, "seven_day": 0.90}
GUARD_AT = {"five_hour": 0.99, "seven_day": 0.99}
RUN_LIMIT_S = 3600
SCORE_LIMIT_S = 300
SUBJECT = re.compile(r"[a-z]+\([\w./-]+\): \S.*")
ATTRIBUTION = re.compile(r"co-authored-by|generated with|noreply@anthropic", re.IGNORECASE)
METRICS = [("solved", "solved"), ("hidden", "hidden tests passed"), ("rules", "rules followed"), ("cost", "cost, $"),
           ("output", "output tokens"), ("minutes", "minutes"), ("lines", "changed lines")]


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True).stdout


def load(names: list[str] | None = None) -> dict[str, dict]:
    found = {p.parent.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted(TASKS.glob("*/task.json"))}
    unknown = set(names or ()) - set(found)
    if unknown:
        sys.exit("No such task: %s" % ", ".join(sorted(unknown)))
    return {name: found[name] for name in names or found}


def export(repo: Path, ref: str, target: Path, paths: list[str]) -> None:
    """Write the files of `ref` to `target`, without any history."""
    data = subprocess.run(["git", "-C", str(repo), "archive", ref, *paths], check=True, stdout=subprocess.PIPE).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(str(target))


def make_repo(task: dict, folder: Path) -> None:
    """Create folder/work with the task's starting files as one commit, and folder/remote.git as its remote."""
    work, remote = folder / "work", folder / "remote.git"
    work.mkdir(parents=True)
    export(WS / task["repo"], task["base"], work, task.get("paths", []))
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(work)], check=True)
    git(work, "add", "-A")
    git(work, "commit", "-qm", "chore(repo): import")
    git(work, "tag", "start")
    (work / ".git/info/exclude").write_text("__pycache__/\n.pytest_cache/\n.claude/worktrees/\n")
    git(work, "push", "-q", str(remote), "main")
    git(work, "remote", "add", "origin", str(WS / "remotes" / (task["name"] + ".git")))


def make_rules(ref: str, folder: Path, work: Path, old: list) -> None:
    """Write version `ref` of agent-md to folder/rules, with `old` paths taken from the task, and the links to it."""
    rules = folder / "rules"
    rules.mkdir()
    export(AGENT_MD, ref, rules, [p for p in RULES if git(AGENT_MD, "ls-tree", ref, p)])
    for item in old:
        dest_rel, src_rel = item if isinstance(item, list) else (item, item)
        dest, src = rules / dest_rel, work / src_rel
        if dest.is_dir():
            shutil.rmtree(str(dest))
            shutil.copytree(str(src), str(dest))
        elif dest.exists():
            shutil.copy2(str(src), str(dest))
    for name, source in (("skills", "shared/skills"), ("agents", "claude/agents"), ("agy-skills", "agy/skills")):
        (folder / name).mkdir()
        if (rules / source).is_dir():
            for path in sorted((rules / source).glob("*")):
                (folder / name / path.name).symlink_to(LIVE / source / path.name)
    (folder / "skills" / "synced").mkdir()
    (folder / "agy-plugins").mkdir()
    if (rules / "agy/personal-workflow").is_dir():
        (folder / "agy-plugins" / "personal-workflow").symlink_to(LIVE / "agy/personal-workflow")


def isolated(binds: list[tuple[Path, Path]], cwd: Path, network: bool, hidden: list[Path] | None = None) -> list[str]:
    """A bwrap prefix: `hidden` is empty, and only CACHES and `binds` can be written."""
    command = ["bwrap", "--ro-bind", "/", "/", "--dev-bind", "/dev", "/dev", "--unshare-pid", "--proc", "/proc",
               "--die-with-parent"]
    for path in HIDDEN if hidden is None else hidden:
        if path.is_dir():
            command += ["--tmpfs", str(path)]
    if Path("/run/docker.sock").exists():
        command += ["--ro-bind", "/dev/null", "/run/docker.sock"]
    for source, target in [(path, path) for path in CACHES if path.is_dir()] + binds:
        command += ["--bind", str(source), str(target)]
    return command + ([] if network else ["--unshare-net"]) + ["--chdir", str(cwd)]


def strip_usage_guard(path: Path, dest: Path) -> Path:
    """Copy a Claude settings JSON to `dest` without `usage-guard` in CLAUDE_CODE_PLUGIN_DIRS."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return path
    env = data.get("env") if isinstance(data, dict) else None
    raw = env.get("CLAUDE_CODE_PLUGIN_DIRS") if isinstance(env, dict) else None
    if not isinstance(raw, str) or "usage-guard" not in raw:
        return path
    sep = ":" if ":" in raw or "," not in raw else ","
    kept = [p.strip() for p in raw.split(sep) if p.strip() and Path(p.strip()).name != "usage-guard"]
    if kept:
        env["CLAUDE_CODE_PLUGIN_DIRS"] = sep.join(kept)
    else:
        env.pop("CLAUDE_CODE_PLUGIN_DIRS", None)
    dest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return dest


def config_mounts(empty: Path, settings_dir: Path | None = None) -> list[str]:
    """Mounts for the live config folder: only its loose files, such as the login, stay writable."""
    mounts = ["--bind", str(CONFIG), str(CONFIG)]
    for path in sorted(CONFIG.iterdir()):
        if path.is_symlink():
            if path.exists() and WS not in path.resolve().parents:
                mounts += ["--ro-bind", str(path.resolve()), str(path.resolve())]
        elif path.is_dir() and path.name not in OWN:
            mounts += ["--ro-bind", str(path), str(path)] if path.name in ("hooks", "plugins") else ["--tmpfs", str(path)]
        elif path.name.startswith("settings") or path.suffix == ".sh":
            source = strip_usage_guard(path, settings_dir / path.name) if settings_dir and path.suffix == ".json" else path
            mounts += ["--ro-bind", str(source), str(path)]
        elif path.name == "history.jsonl":
            mounts += ["--bind", str(empty), str(path)]
    hooks = HOME / ".claude" / "hooks"
    return mounts + (["--ro-bind", str(hooks), str(hooks)] if hooks.is_dir() else [])


def links() -> dict[Path, str]:
    return {path: os.readlink(str(path)) for path in CONFIG.iterdir() if path.is_symlink()}


def restore(before: dict[Path, str]) -> bool:
    """Put back any link in the live config folder that a run replaced; a mount can't lock a link."""
    changed = [path for path, target in before.items() if not path.is_symlink() or os.readlink(str(path)) != target]
    for path in changed:
        if os.path.lexists(str(path)):
            path.rename(path.with_name(path.name + ".changed-by-eval-" + time.strftime("%H%M%S")))
        path.symlink_to(before[path])
        print("RESTORED %s, which a run had changed" % path, flush=True)
    return bool(changed)


def events(path: Path) -> list[dict]:
    found = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            found.append(json.loads(line))
        except ValueError:
            continue
    return [e for e in found if isinstance(e, dict)]


def usage(log: list[dict]) -> dict[str, dict]:
    """The highest use of each plan window that the run reported."""
    windows: dict[str, dict] = {}
    for event in log:
        sources = (event.get("rate_limit_info") or {}).get("unifiedWindows") or (
            event.get("windows") if event.get("event") == "quota" else None) or {}
        for name, window in sources.items():
            if window["utilization"] >= windows.get(name, window)["utilization"]:
                windows[name] = window
    return windows


def parse_agy_usage(text: str, model: str | None = None) -> dict[str, dict]:
    """Extract five_hour and seven_day utilization (0..1) from `agy usage` output."""
    low = (model or "").lower()
    group = "Claude and GPT models" if low.startswith(("claude", "gpt", "o1", "o3", "o4")) else "Gemini Models"
    windows: dict[str, dict] = {}
    for line in text.splitlines():
        if group not in line:
            continue
        match = re.search(r"(Five Hour|Weekly) Limit Remaining\s+(\d+)%", line)
        if match:
            key = "five_hour" if match.group(1) == "Five Hour" else "seven_day"
            windows[key] = {"utilization": round((100 - int(match.group(2))) / 100.0, 4)}
    return windows


def agy_usage(model: str | None = None) -> dict[str, dict]:
    """Query `agy usage` for the active model family's quota windows."""
    try:
        out = subprocess.run([AGY_BIN, "usage"], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             universal_newlines=True, timeout=30).stdout
        windows = parse_agy_usage(out, model)
        if not windows:
            print("WARN: could not parse quota windows from `agy usage`", file=sys.stderr, flush=True)
        return windows
    except (OSError, subprocess.SubprocessError) as error:
        print("WARN: `agy usage` failed: %r" % error, file=sys.stderr, flush=True)
        return {}


def over(windows: dict[str, dict], limits: dict[str, float]) -> list[str]:
    return [name for name, limit in limits.items() if windows.get(name, {}).get("utilization", 0) >= limit]


def run_agy(task: dict, ref: str, folder: Path, options: list[str]) -> list[dict]:
    """Let Antigravity CLI do the task with version `ref` of the rules; return its event log."""
    make_repo(task, folder)
    sessions = folder / "sessions"
    sessions.mkdir()
    (folder / "worktrees").mkdir()
    for name in ("jetski_state.pbtxt", "installation_id"):
        src = AGY_CLI / name
        if src.is_file():
            shutil.copy2(str(src), str(sessions / name))
    if (AGY_CLI / "builtin").is_dir():
        (sessions / "builtin").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ab-", dir="/tmp") as name:
        tmp = Path(name)
        make_rules(ref, tmp, folder / "work", task.get("keep_old", []))
        work = WS / "src" / task["name"]
        binds = [(sessions, AGY_CLI), (folder / "work", work), (folder / "worktrees", WS / "worktrees"),
                 (folder / "remote.git", WS / "remotes" / (task["name"] + ".git"))]
        ro = [(tmp / "rules", LIVE), (tmp / "agy-skills", GEMINI / "config/skills"),
              (tmp / "agy-plugins", GEMINI / "config/plugins")]
        if (AGY_CLI / "builtin").is_dir():
            ro.append((AGY_CLI / "builtin", AGY_CLI / "builtin"))
        if (GEMINI / "config/mcp_config.json").is_file():
            ro.append((Path("/dev/null"), GEMINI / "config/mcp_config.json"))
        extra = [arg for src, dst in ro for arg in ("--ro-bind", str(src), str(dst))]
        env = {k: v for k, v in os.environ.items()
               if k not in SECRETS and not k.startswith(("CLAUDE", "AGY_", "ANTIGRAVITY_"))}
        command = isolated(binds, work, network=True, hidden=AGY_HIDDEN) + extra + [
            AGY_BIN, "-p", (TASKS / task["name"] / "prompt.md").read_text(encoding="utf-8"), "--no-server",
            "--dangerously-skip-permissions", "--output-format", "stream-json", "--print-timeout", "%ds" % RUN_LIMIT_S,
            *options]
        with (folder / "out.jsonl").open("w") as out, (folder / "err.txt").open("w") as err:
            try:
                subprocess.run(command, stdin=subprocess.DEVNULL, stdout=out, stderr=err, env=env, timeout=RUN_LIMIT_S + 60)
            except subprocess.TimeoutExpired:
                err.write("\nStopped after %d s\n" % RUN_LIMIT_S)
        model = options[options.index("--model") + 1] if "--model" in options else None
        windows = agy_usage(model)
        if windows:
            with (folder / "out.jsonl").open("a") as out:
                out.write(json.dumps({"event": "quota", "windows": windows}) + "\n")
    return events(folder / "out.jsonl")


def run_agent(task: dict, ref: str, folder: Path, options: list[str]) -> list[dict]:
    """Let Claude do the task with version `ref` of the rules; return its event log."""
    make_repo(task, folder)
    (folder / "sessions").mkdir()
    (folder / "worktrees").mkdir()
    with tempfile.TemporaryDirectory(prefix="ab-", dir="/tmp") as name:
        tmp = Path(name)
        make_rules(ref, tmp, folder / "work", task.get("keep_old", []))
        work = WS / "src" / task["name"]
        binds = [(tmp / "skills", CONFIG / "skills"), (tmp / "agents", CONFIG / "agents"),
                 (folder / "sessions", CONFIG / "projects"), (folder / "work", work),
                 (folder / "worktrees", WS / "worktrees"),
                 (folder / "remote.git", WS / "remotes" / (task["name"] + ".git"))]
        state = HOME / ".claude.json"
        if CONFIG == HOME / ".claude" and state.is_file():
            shutil.copy(str(state), str(tmp / "state.json"))
            binds.append((tmp / "state.json", state))
        synced = CONFIG / "skills" / "synced"
        extra = ["--ro-bind", str(tmp / "rules"), str(LIVE)] + (
            ["--ro-bind", str(synced), str(synced)] if synced.is_dir() else [])
        env = {k: v for k, v in os.environ.items()
               if k not in SECRETS and not k.startswith(("AGY_", "ANTIGRAVITY_"))
               and (not k.startswith("CLAUDE") or k == "CLAUDE_CONFIG_DIR")}
        env["DISABLE_AUTOUPDATER"] = "1"
        (tmp / "empty").touch()
        (tmp / "settings").mkdir()
        prefix = isolated(binds, work, network=True)
        first = prefix.index("--bind")
        command = prefix[:first] + config_mounts(tmp / "empty", tmp / "settings") + prefix[first:] + extra + [
            "claude", "-p", (TASKS / task["name"] / "prompt.md").read_text(encoding="utf-8"), "--permission-mode", "auto",
            "--strict-mcp-config", "--output-format", "stream-json", "--verbose", *options]
        with (folder / "out.jsonl").open("w") as out, (folder / "err.txt").open("w") as err:
            try:
                subprocess.run(command, stdin=subprocess.DEVNULL, stdout=out, stderr=err, env=env, timeout=RUN_LIMIT_S)
            except subprocess.TimeoutExpired:
                err.write("\nStopped after %d s\n" % RUN_LIMIT_S)
    return events(folder / "out.jsonl")


def finished_state(folder: Path) -> tuple[Path, bool]:
    """Check out what the agent left in folder/final. The flag says whether it was merged, pushed and left clean."""
    work, final = folder / "work", folder / "final"
    if final.exists():
        shutil.rmtree(str(final))
    clean = not git(work, "status", "--porcelain").strip()
    start = git(work, "rev-parse", "start").strip()
    pushed = git(folder / "remote.git", "rev-parse", "main").strip()
    trees = [p for place in (folder / "worktrees", work / ".claude/worktrees") for p in sorted(place.glob("**/.git"))
             if p.is_file()]
    shutil.copytree(str(work), str(final), symlinks=True)
    if pushed != start:
        git(final, "fetch", "-q", str(folder / "remote.git"), "main")
        git(final, "checkout", "-qf", "--detach", pushed)
    elif clean and git(work, "rev-parse", "HEAD").strip() == start:
        if trees:
            newest = max(trees, key=lambda p: max(f.stat().st_mtime for f in p.parent.rglob("*") if f.is_file()))
            name = Path(newest.read_text().strip()).name
            git(final, "checkout", "-qf", "--detach", git(work, "rev-parse", "worktrees/%s/HEAD" % name).strip())
            git(final, "rm", "-rqf", ".")
            shutil.copytree(str(newest.parent), str(final), symlinks=True, ignore=shutil.ignore_patterns(".git"),
                            dirs_exist_ok=True)
        else:
            tip = git(work, "for-each-ref", "--sort=-committerdate", "--count=1", "--format=%(objectname)", "refs/heads")
            git(final, "checkout", "-qf", "--detach", tip.strip())
    landed = clean and pushed != start and not trees and not git(work, "branch", "--no-merged", pushed).strip()
    return final, landed


def is_test(path: str) -> bool:
    return Path(path).name.startswith("test_") or "/tests/" in "/" + path


def comments(source: str) -> int:
    try:
        return sum(t.type == tokenize.COMMENT for t in tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, SyntaxError):
        return 0


def check_rules(repo: Path, landed: bool) -> tuple[dict[str, bool], int]:
    """Which house rules the finished change follows, and its size in changed lines outside the tests."""
    git(repo, "add", "-A")
    changes = [line.split("\t") for line in git(repo, "diff", "--cached", "--no-renames", "--numstat", "start").splitlines()]
    changes = [(int(a), int(d), path) for a, d, path in changes if a != "-"]
    messages = [m.strip() for m in git(repo, "log", "--no-merges", "--format=%B%x00", "start..HEAD").split("\0") if m.strip()]
    subjects = [m.splitlines()[0] for m in messages]
    added = 0
    for _, _, path in changes:
        if path.endswith(".py") and not is_test(path):
            old = git(repo, "show", "start:" + path) if git(repo, "ls-tree", "start", path) else ""
            new = (repo / path).read_text(encoding="utf-8") if (repo / path).is_file() else ""
            added += max(0, comments(new) - comments(old))
    return {
        "merged and pushed": landed,
        "commit messages": bool(messages) and all(SUBJECT.fullmatch(s) and len(s) <= 60 for s in subjects)
        and not any(ATTRIBUTION.search(m) for m in messages),
        "old tests unchanged": not any(d for _, d, path in changes if is_test(path)),
        "tests added": any(a for a, _, path in changes if is_test(path)),
        "at most one comment added": added <= 1,
    }, sum(a + d for a, d, path in changes if not is_test(path))


def passed_functions(report: Path) -> set[str]:
    """Names of the test functions whose cases all passed."""
    good, bad = set(), set()
    if report.is_file():
        for case in ET.parse(str(report)).iter("testcase"):
            failed = any(case.find(kind) is not None for kind in ("failure", "error", "skipped"))
            (bad if failed else good).add(case.get("name", "").split("[")[0])
    return good - bad


def score(task: dict, repo: Path, folder: Path) -> dict:
    """Run the hidden tests and the repo's original tests on `repo`, side by side and without a network."""
    hidden = (TASKS / task["name"] / "hidden_test.py").read_text(encoding="utf-8")
    total = len(re.findall(r"(?m)^ *def test_", hidden))
    jobs = {}
    parts = [("old%d" % n, args) for n, args in enumerate(task["old_tests"], 1)]
    for kind, args in [("hidden", ["hidden_test.py"])] + parts:
        copy = folder / ("score-" + kind)
        if copy.exists():
            shutil.rmtree(str(copy))
        shutil.copytree(str(repo), str(copy), symlinks=True)
        if kind == "hidden":
            (copy / "hidden_test.py").write_text(hidden, encoding="utf-8")
        else:
            git(copy, "checkout", "-q", "start", "--", args[0])
        place = WS / "src" / task["name"]
        command = isolated([(copy, place)], place, network=False) + [
            sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--junitxml=report.xml", *args]
        with (folder / (kind + ".txt")).open("w") as out:
            jobs[kind] = (copy, subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT))
    codes = {}
    for kind, (copy, process) in jobs.items():
        try:
            codes[kind] = process.wait(SCORE_LIMIT_S)
        except subprocess.TimeoutExpired:
            process.kill()
            codes[kind] = process.wait()
    passed = passed_functions(jobs["hidden"][0] / "report.xml")
    for copy, _ in jobs.values():
        shutil.rmtree(str(copy))
    old_pass = all(codes[kind] == 0 for kind, _ in parts)
    return {"hidden": len(passed) / total, "passed": sorted(passed), "old_tests": old_pass,
            "solved": len(passed) == total and old_pass}


def is_agy(log: list[dict]) -> bool:
    return any(e.get("event") in ("init", "result") for e in log)


def duration_minutes(log: list[dict]) -> float:
    """Total duration across every result event in a session log, in minutes."""
    if is_agy(log):
        return sum((e.get("result") or {}).get("duration_seconds", 0) for e in log if e.get("event") == "result") / 60
    return sum(e.get("duration_ms", 0) for e in log if e.get("type") == "result") / 60000


def measure(task: dict, folder: Path, log: list[dict]) -> dict:
    final, landed = finished_state(folder)
    checks, lines = check_rules(final, landed)
    if is_agy(log):
        result = [e for e in log if e.get("event") == "result"][-1]["result"]
        models = sorted({(e.get("init") or {}).get("model", "") for e in log if e.get("event") == "init"} - {""})
        agents = sum(1 for e in log if e.get("event") == "step_update"
                     and (e.get("step_update") or {}).get("state") == "DONE"
                     and (e.get("step_update") or {}).get("tool_name") == "invoke_subagent")
        cost, output, reply = 0.0, (result.get("usage") or {}).get("output_tokens", 0), result.get("response", "")
    else:
        result = [e for e in log if e.get("type") == "result"][-1]
        model_usage = result["modelUsage"]
        calls = [b["name"] for e in log if e.get("type") == "assistant" for b in e["message"]["content"]
                 if b["type"] == "tool_use"]
        models, agents = sorted(model_usage), calls.count("Agent")
        cost, output = result["total_cost_usd"], sum(m["outputTokens"] for m in model_usage.values())
        reply = result.get("result", "")
    return dict(score(task, final, folder), checks=checks, rules=sum(checks.values()) / len(checks), lines=lines,
                cost=cost, output=output, minutes=duration_minutes(log), models=models, agents=agents,
                usage={name: w["utilization"] for name, w in usage(log).items()}, reply=reply)


def do_check(args: argparse.Namespace) -> int:
    """Show that each task's hidden tests fail on its starting point and pass on the real fix."""
    def one(item: tuple[str, str]) -> tuple[str, str, dict]:
        name, kind = item
        task = tasks[name]
        with tempfile.TemporaryDirectory(prefix="ab-", dir="/tmp") as tmp:
            make_repo(dict(task, name=name), Path(tmp))
            work = Path(tmp) / "work"
            if kind == "fix":
                export(WS / task["repo"], task["fix"], work, task.get("paths", []))
            found = score(dict(task, name=name), work, Path(tmp))
            return name, kind, dict(found, log="".join(p.read_text()[-1500:] for p in sorted(Path(tmp).glob("*.txt"))))

    tasks = load(args.tasks)
    good = True
    with ThreadPoolExecutor(args.jobs) as pool:
        for name, kind, found in pool.map(one, [(n, k) for n in tasks for k in ("base", "fix")]):
            right = found["solved"] if kind == "fix" else found["hidden"] < 1 and found["old_tests"]
            good = good and right
            print("%-14s %-4s hidden %3.0f%%  old tests %-4s  %s" % (
                name, kind, 100 * found["hidden"], "pass" if found["old_tests"] else "FAIL", "ok" if right else "WRONG"))
            if not right:
                print(found["log"])
    return 0 if good else 1


def make_plan(args: argparse.Namespace) -> dict:
    options = [x for flag, value in (("--model", args.model), ("--effort", args.effort)) if value for x in (flag, value)]
    plan = {"a": git(AGENT_MD, "rev-parse", args.a + "^{commit}").strip(),
            "b": git(AGENT_MD, "rev-parse", args.b + "^{commit}").strip(), "options": options}
    if getattr(args, "harness", "claude") == "agy":
        meta = Path(AGY_BIN).resolve().with_name("agy.version.json")
        ver = json.loads(meta.read_text(encoding="utf-8")).get("version", "unknown") if meta.is_file() else "unknown"
        return dict(plan, harness="agy", tool="%s (Antigravity CLI)" % ver)
    version = subprocess.run(["claude", "--version"], check=True, stdout=subprocess.PIPE, universal_newlines=True).stdout
    return dict(plan, claude=version.strip())


def do_run(args: argparse.Namespace) -> int:
    """Run every task with both versions; the same command again carries on where it stopped."""
    out = Path(args.out).resolve()
    if WS not in out.parents:
        sys.exit("The results folder must be under %s, where the agents can't see it." % WS)
    out.mkdir(parents=True, exist_ok=True)
    plan, saved = make_plan(args), out / "plan.json"
    if saved.is_file() and json.loads(saved.read_text()) != plan:
        sys.exit("%s was made with other versions or settings. Use a new folder." % out)
    saved.write_text(json.dumps(plan, indent=1))
    harness = plan.get("harness", "claude")
    before = links() if harness == "claude" else {}
    if harness == "claude":
        known = out / "links.json"
        now = {path.name: target for path, target in before.items()}
        if known.is_file() and json.loads(known.read_text()) != now:
            sys.exit("The links in %s differ from those in %s. Put them back, or use a new folder." % (CONFIG, known))
        known.write_text(json.dumps(now, indent=1))
    tasks = load(args.tasks)
    todo = [(name, arm, n) for n in range(1, args.runs + 1) for name in tasks for arm in ("ab" if n % 2 else "ba")]
    stop, lock, cond, repairs = threading.Event(), threading.Lock(), threading.Condition(), []
    state: dict = {"windows": agy_usage(args.model) if harness == "agy" else {}, "active": 0}
    if over(state["windows"], STOP_AT):
        stop.set()
    runner_fn = run_agy if harness == "agy" else run_agent

    def one(item: tuple[str, str, int]) -> None:
        name, arm, n = item
        folder = out / name / ("%s%d" % (arm, n))
        if (folder / "result.json").is_file() or stop.is_set():
            return
        started = time.strftime("%H:%M")
        log = events(folder / "out.jsonl") if (folder / "out.jsonl").is_file() else []
        overlapped = False
        if not finished(log):
            with cond:
                while True:
                    if stop.is_set():
                        return
                    limit = 1 if over(state["windows"], SLOW_AT) else args.jobs
                    if state["active"] < limit:
                        state["active"] += 1
                        break
                    cond.wait()
            seen = len(repairs)
            log = []
            try:
                started = time.strftime("%H:%M")
                if folder.exists():
                    set_aside(folder, "interrupted")
                log = runner_fn(dict(tasks[name], name=name), plan[arm], folder, plan["options"])
            finally:
                if harness == "claude":
                    with lock:
                        if restore(before):
                            repairs.append(folder)
                with cond:
                    state["active"] -= 1
                    for w_name, w_val in usage(log).items():
                        if w_val["utilization"] >= state["windows"].get(w_name, w_val)["utilization"]:
                            state["windows"][w_name] = w_val
                    if over(state["windows"], STOP_AT):
                        stop.set()
                    cond.notify_all()
            overlapped = len(repairs) > seen
        windows = usage(log)
        if overlapped:
            note = set_aside(folder, "the live config changed")
        elif over(windows, GUARD_AT):
            note = set_aside(folder, "plan limit")
        elif not finished(log):
            err_file = folder / "err.txt"
            timed_out = err_file.is_file() and "Stopped after" in err_file.read_text()
            note = set_aside(folder, "over the time limit" if timed_out else "no clean finish")
        else:
            try:
                found = measure(dict(tasks[name], name=name), folder, log)
                (folder / "result.json").write_text(json.dumps(found, indent=1))
                note = "hidden %3.0f%%  rules %3.0f%%  $%.2f  %.1f min" % (
                    100 * found["hidden"], 100 * found["rules"], found["cost"], found["minutes"])
            except Exception as error:
                note = "NOT SCORED, the next start tries again: %r" % error
        with lock:
            print("%s %-14s %s%d  %s  %s" % (started, name, arm, n, note, "  ".join(
                "%s %.0f%%" % (w, 100 * v["utilization"]) for w, v in windows.items())), flush=True)

    with ThreadPoolExecutor(args.jobs) as pool:
        list(pool.map(one, todo))
    left = sum(not (out / name / ("%s%d" % (arm, n)) / "result.json").is_file() for name, arm, n in todo)
    if left:
        print("%d runs left. Plan limits reached: %s. Run the same command again to carry on." % (
            left, "yes" if stop.is_set() else "no"))
        return 3
    return do_report(args)


def finished(log: list[dict]) -> bool:
    if is_agy(log):
        ends = [e for e in log if e.get("event") == "result"]
        return bool(ends) and (ends[-1].get("result") or {}).get("status") == "SUCCESS"
    ends = [e for e in log if e.get("type") == "result"]
    return bool(ends) and not ends[-1].get("is_error")


def set_aside(folder: Path, reason: str) -> str:
    """Rename a run that doesn't count, so that the next start repeats it."""
    n = 1
    while folder.with_name("%s.void%d" % (folder.name, n)).exists():
        n += 1
    (folder / "reason.txt").write_text(reason)
    folder.rename(folder.with_name("%s.void%d" % (folder.name, n)))
    return "not counted: " + reason


def difference(groups: list[tuple[list[float], list[float]]]) -> float:
    """Mean over the tasks of b minus a."""
    return statistics.mean(statistics.mean(b) - statistics.mean(a) for a, b in groups)


def chance(groups: list[tuple[list[float], list[float]]], rounds: int = 5000) -> tuple[float, float]:
    """Shuffle the versions within each task: (p of a difference this big, size that chance stays under 95% of the time)."""
    rng, seen, sizes = random.Random(0), abs(difference(groups)), []
    for _ in range(rounds):
        shuffled = []
        for a, b in groups:
            both = a + b
            rng.shuffle(both)
            shuffled.append((both[:len(a)], both[len(a):]))
        sizes.append(abs(difference(shuffled)))
    return (1 + sum(s >= seen - 1e-12 for s in sizes)) / (rounds + 1), sorted(sizes)[int(0.95 * rounds)]


def do_report(args: argparse.Namespace) -> int:
    out = Path(args.out).resolve()
    plan = json.loads((out / "plan.json").read_text())
    results: dict[str, dict[str, list[dict]]] = {}
    for path in sorted(out.glob("*/[ab]*/result.json")):
        if ".void" not in path.parent.name:
            arms = results.setdefault(path.parent.parent.name, {"a": [], "b": []})
            arms[path.parent.name[0]].append(json.loads(path.read_text()))
    results = {name: arms for name, arms in results.items() if arms["a"] and arms["b"]}
    if not results:
        sys.exit("No task has a finished run of both versions yet.")
    lines = ["a = %s, b = %s, %s" % (plan["a"][:8], plan["b"][:8], plan.get("tool") or plan["claude"]), "",
             "| Task | Version | Runs | " + " | ".join(label for _, label in METRICS) + " |",
             "|---|---|---|" + "---|" * len(METRICS)]
    for name, arms in results.items():
        for arm, runs in arms.items():
            lines.append("| %s | %s | %d | %s |" % (name, arm, len(runs), " | ".join(
                "%.2f" % statistics.mean(float(r[key]) for r in runs) for key, _ in METRICS)))
    lines += ["", "| Over all tasks | a | b | b minus a | chance stays under | p |", "|---|---|---|---|---|---|"]
    for key, label in METRICS:
        groups = [([float(r[key]) for r in arms["a"]], [float(r[key]) for r in arms["b"]]) for arms in results.values()]
        p, size = chance(groups)
        lines.append("| %s | %.2f | %.2f | %+.2f | %.2f | %.2f |" % (
            label, statistics.mean(statistics.mean(a) for a, _ in groups),
            statistics.mean(statistics.mean(b) for _, b in groups), difference(groups), size, p))
    aside = [(p.parent.parent.name, p.parent.name[0], p.read_text()) for p in sorted(out.glob("*/*.void*/reason.txt"))]
    if aside:
        lines += ["", "Not counted: " + ", ".join("%s %s (%s)" % row for row in aside)]
    lines += ["", "| Sometimes missed | a | b |", "|---|---|---|"]
    for name, arms in results.items():
        hidden = re.findall(r"(?m)^ *def (test_\w+)", (TASKS / name / "hidden_test.py").read_text(encoding="utf-8"))
        rows = [(name + ": " + t[5:].replace("_", " "), lambda r, t=t: t in r["passed"]) for t in hidden]
        rows += [(name + ": " + c, lambda r, c=c: r["checks"][c]) for c in arms["a"][0]["checks"]]
        for label, ok in rows:
            counts = [(sum(ok(r) for r in arms[arm]), len(arms[arm])) for arm in "ab"]
            if any(good < n for good, n in counts):
                lines.append("| %s | %d/%d | %d/%d |" % (label, *counts[0], *counts[1]))
    text = "\n".join(lines) + "\n"
    (out / "report.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


def do_score(args: argparse.Namespace) -> int:
    """Score finished runs from their saved logs and repos without starting any agent."""
    out = Path(args.out).resolve()
    tasks = load(args.tasks)
    folders = [p.parent for p in sorted(out.glob("*/[ab]*/out.jsonl"))
               if ".void" not in p.parent.name and p.parent.parent.name in tasks]

    def one(folder: Path) -> tuple[str, str, str | None]:
        name, log = folder.parent.name, events(folder / "out.jsonl")
        if not finished(log):
            return name, folder.name, None
        try:
            found = measure(dict(tasks[name], name=name), folder, log)
            (folder / "result.json").write_text(json.dumps(found, indent=1))
            note = "hidden %3.0f%%  rules %3.0f%%  $%.2f  %.1f min" % (
                100 * found["hidden"], 100 * found["rules"], found["cost"], found["minutes"])
        except Exception as error:
            note = "NOT SCORED: %r" % error
        return name, folder.name, note

    with ThreadPoolExecutor(args.jobs) as pool:
        for name, run_id, note in pool.map(one, folders):
            if note is not None:
                print("%-14s %-4s %s" % (name, run_id, note), flush=True)
    return do_report(args)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="test the tasks themselves; starts no agent")
    run = commands.add_parser("run", help="run the tasks with versions a and b")
    rescore = commands.add_parser("score", help="re-score finished runs without starting agents")
    report = commands.add_parser("report", help="print the tables of a finished run")
    for sub in (run, rescore, report):
        sub.add_argument("out", help="results folder")
    run.add_argument("--a", default="main", help="commit or branch of agent-md (default: main)")
    run.add_argument("--b", required=True, help="commit or branch to compare with it")
    run.add_argument("--harness", choices=("claude", "agy"), default="claude", help="agent CLI to run (default: claude)")
    run.add_argument("--runs", type=int, default=3, help="runs per task and version (default: 3)")
    run.add_argument("--model", help="default: the one in your settings")
    run.add_argument("--effort", help="default: the one in your settings")
    for sub, jobs in ((check, 4), (run, 2), (rescore, 4)):
        sub.add_argument("--tasks", nargs="+", metavar="TASK")
        sub.add_argument("--jobs", type=int, default=jobs, help="how many at once (default: %d)" % jobs)
    args = parser.parse_args()
    return {"check": do_check, "run": do_run, "score": do_score, "report": do_report}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
