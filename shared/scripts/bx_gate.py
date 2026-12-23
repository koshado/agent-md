#!/usr/bin/env python3
"""One-command check for zmq_ws bxmw packages: full (bxbuild, tests), --quick per commit, or --worktree."""
import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

CPP_EXTS = (".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx")
SHARED_SOURCES = ("bxmw", "bxschema")
BUILD_ERR_RE = re.compile(
    r"(?:\berror:|\bfatal error:|\bundefined reference\b|\bCMake Error\b|\bFAILED:)",
    re.IGNORECASE,
)
GTEST_SUMMARY_RE = re.compile(r"^\[\s*(?:PASSED|FAILED|=+)\s*\]")
GTEST_FAIL_LINE_RE = re.compile(r"^\[\s*FAILED\s*\]|:\d+:\s*Failure$|Expected:|Actual:|Value of:")
CMAKE_SUFFIXES = ("CMakeLists.txt", ".cmake")
MAKE_TARGET_RE = re.compile(r"^# Target rules for targets named (unit_test_\S+)")
# Matches bxbuild's default (half the cores), capped at 8 so other sessions and training keep CPU.
QUICK_JOBS = min(8, max(1, (os.cpu_count() or 2) // 2))


def find_running_bxbuilds(proc_root="/proc", self_pid=None, ws=None):
    """Return list of (pid, cmdline) for active bxtool_build executables (optionally scoped to `ws`)."""
    if self_pid is None:
        self_pid = os.getpid()
    found = []
    if not proc_root or not os.path.isdir(proc_root):
        return found
    ws_norm = os.path.abspath(ws) if ws else None
    for entry in os.listdir(proc_root):
        if not entry.isdigit():
            continue
        pid = int(entry)
        if pid == self_pid:
            continue
        try:
            with open(os.path.join(proc_root, entry, "cmdline"), "rb") as f:
                raw = f.read()
        except OSError:
            continue
        parts = [p.decode("utf-8", "replace") for p in raw.split(b"\x00") if p]
        if not parts:
            continue
        exe = os.path.basename(parts[0])
        is_bx = exe == "bxtool_build" or (
            exe.startswith("python") and len(parts) > 1 and os.path.basename(parts[1]) == "bxtool_build.py"
        )
        if not is_bx:
            continue
        if ws_norm and parts[0].startswith("/") and not os.path.abspath(parts[0]).startswith(ws_norm + os.sep):
            continue
        found.append((pid, " ".join(parts)))
    return found


def resolve_workspace(ws_arg, cwd=None):
    """Find workspace root containing build/setup.sh."""
    if ws_arg:
        return os.path.abspath(ws_arg)
    cur = os.path.abspath(cwd or os.getcwd())
    while True:
        if os.path.isfile(os.path.join(cur, "build", "setup.sh")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return "/mnt/hdd/zmq_ws"


def resolve_repo(ws, pkg):
    """Locate package source directory under <ws>/src."""
    direct = os.path.join(ws, "src", pkg)
    if os.path.isdir(direct):
        return direct
    nested = os.path.join(ws, "src", "dev_tools", pkg)
    if os.path.isdir(nested):
        return nested
    return direct


def bx_env(base_env=None):
    """Build PATH with ~/.local/bin and /usr/bin ahead of pyenv so bx tools and cmake 4.x resolve."""
    env = dict(os.environ if base_env is None else base_env)
    home = env.get("HOME", os.path.expanduser("~"))
    prefix = "%s:/usr/bin" % os.path.join(home, ".local", "bin")
    existing = env.get("PATH", "")
    env["PATH"] = "%s:%s" % (prefix, existing) if existing else prefix
    env.pop("BX_PREFIX_PATH", None)
    env.pop("BX_SOURCE_DIR", None)
    return env


def run_bx_alias(ws, alias_cmd, env=None):
    """Run a sanctioned bx* alias inside bash after sourcing <ws>/build/setup.sh."""
    setup_sh = os.path.join(ws, "build", "setup.sh")
    src_dir = os.path.join(ws, "src")
    script = "shopt -s expand_aliases\nsource %s\ncd %s\n%s\n" % (
        shlex.quote(setup_sh),
        shlex.quote(src_dir),
        alias_cmd,
    )
    t0 = time.perf_counter()
    proc = subprocess.run(
        ["/bin/bash", "-c", script],
        cwd=src_dir,
        env=bx_env(env),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
        check=False,
    )
    return proc.returncode, proc.stdout, time.perf_counter() - t0


def summarize_build_output(text, returncode):
    lines = [l for l in text.splitlines() if l.strip()]
    if returncode == 0:
        return lines[-2:] if lines else ["build ok"]
    err_lines = [l for l in lines if BUILD_ERR_RE.search(l)]
    if err_lines:
        return err_lines[:25]
    return lines[-25:] if lines else ["(no output)"]


def summarize_gtest_output(text, returncode):
    lines = [l for l in text.splitlines() if l.strip()]
    if returncode == 0:
        summary = [l for l in lines if GTEST_SUMMARY_RE.match(l)]
        return summary[-2:] if summary else lines[-3:]
    bad = [l for l in lines if GTEST_FAIL_LINE_RE.search(l)]
    return bad[:30] if bad else lines[-30:]


def discover_gtest_binaries(ws, pkg):
    """Find executable unit_test_* binaries in <ws>/build/<pkg>."""
    build_dir = os.path.join(ws, "build", pkg)
    if not os.path.isdir(build_dir):
        return []
    bins = []
    for name in sorted(os.listdir(build_dir)):
        if not name.startswith("unit_test_"):
            continue
        full = os.path.join(build_dir, name)
        if os.path.isfile(full) and os.access(full, os.X_OK):
            bins.append(full)
    return bins


def discover_python_test_dirs(repo):
    """Find known fast unittest directories inside a zmq_ws package."""
    dirs = []
    for rel in ("scripts/eval_ml", "tests"):
        full = os.path.join(repo, rel)
        if os.path.isdir(full) and any(
            f.startswith("test_") and f.endswith(".py") for f in os.listdir(full)
        ):
            dirs.append(full)
    return dirs


def run_syntax_check(ws, pkg, env=None):
    """Run compile_check_syntax --critical <pkg> from <ws>/src (avoids silent false-PASS)."""
    checker = os.path.join(ws, "build", "bxmw", "compile_check_syntax")
    if not os.path.isfile(checker):
        return None
    src_dir = os.path.join(ws, "src")
    t0 = time.perf_counter()
    proc = subprocess.run(
        [checker, "--critical", pkg],
        cwd=src_dir,
        env=bx_env(env),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
        check=False,
    )
    dt = time.perf_counter() - t0
    lines = [l for l in proc.stdout.splitlines() if l.strip()]
    summary = lines[-2:] if proc.returncode == 0 else lines[-25:]
    return {"name": "syntax", "returncode": proc.returncode, "elapsed_s": dt, "output": summary}


def cmake_command(build_dir):
    """Return the cmake that configured `build_dir` (its CMakeCache.txt), else the PATH's cmake."""
    try:
        with open(os.path.join(build_dir, "CMakeCache.txt"), encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("CMAKE_COMMAND:INTERNAL="):
                    return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return "cmake"


def makefile_test_targets(build_dir):
    """unit_test_* targets the build tree's Makefile defines (empty when it has none or no Makefile)."""
    try:
        with open(os.path.join(build_dir, "Makefile"), encoding="utf-8", errors="replace") as f:
            return sorted({m.group(1) for m in map(MAKE_TARGET_RE.match, f) if m})
    except OSError:
        return []


def newest_mtime(root_dir, suffixes):
    newest = 0.0
    for root, dirs, files in os.walk(root_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            if name.endswith(suffixes):
                newest = max(newest, os.path.getmtime(os.path.join(root, name)))
    return newest


def prepare_worktree(main_ws, root, pkg):
    """Set up a task folder `root` (holding src/<pkg> as a git worktree) to build against the main workspace's packages.
    Returns the configure step, or None when the package is already configured."""
    repo = resolve_repo(root, pkg)
    build_dir = os.path.join(root, "build", pkg)
    for name in SHARED_SOURCES:
        link = os.path.join(root, "src", name)
        if name == pkg or (os.path.isdir(link) and not os.path.islink(link)):
            raise RuntimeError("%s must be changed in the main checkout: every package builds against that copy." % name)
        if not os.path.lexists(link):
            os.symlink(os.path.join(main_ws, "src", name), link)
    if os.path.islink(build_dir) or os.path.islink(repo):
        raise RuntimeError("%s and %s must be real folders of the task folder, not links." % (repo, build_dir))
    os.makedirs(build_dir, exist_ok=True)
    bxmw_build = os.path.join(root, "build", "bxmw")
    if not os.path.lexists(bxmw_build):
        os.symlink(os.path.join(main_ws, "build", "bxmw"), bxmw_build)
    for name in ("config", "launch"):
        src = os.path.join(repo, name)
        if os.path.isdir(src):
            dst = os.path.join(build_dir, name)
            shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(src, dst)
    if os.path.isfile(os.path.join(build_dir, "Makefile")):
        return None
    main_build = os.path.join(main_ws, "build")
    prefixes = [os.path.join(main_build, d) for d in sorted(os.listdir(main_build)) if d != pkg and os.path.isdir(os.path.join(main_build, d))]
    cmd = [
        cmake_command(os.path.join(main_ws, "build", pkg)), "-S", repo, "-B", build_dir,
        "-DCMAKE_INSTALL_PREFIX=" + build_dir, "-DCMAKE_PREFIX_PATH=" + ";".join(prefixes),
    ]
    if shutil.which("ccache"):
        cmd += ["-DCMAKE_C_COMPILER_LAUNCHER=ccache", "-DCMAKE_CXX_COMPILER_LAUNCHER=ccache"]
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, env=bx_env(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, check=False)
    dt = time.perf_counter() - t0
    return {"name": "configure", "returncode": proc.returncode, "elapsed_s": dt, "output": summarize_build_output(proc.stdout, proc.returncode)}


def format_worktree(root, pkg):
    """Format the task folder's own copy of `pkg`: the tool looks for src/ in its working folder first."""
    t0 = time.perf_counter()
    proc = subprocess.run(
        [os.path.join(root, "build", "bxmw", "compile_check_syntax"), "--clangformat", pkg],
        cwd=root,
        env=bx_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
        check=False,
    )
    return proc.returncode, proc.stdout, time.perf_counter() - t0


def worktree_env(root):
    """bx_env with ccache set to share compiled files between task folders."""
    return dict(bx_env(), CCACHE_BASEDIR=root, CCACHE_NOHASHDIR="1")


def build_quick(ws, pkg, repo, all_targets=False, env=None):
    """Build the unit_test_* targets in the package's existing tree, or every target when asked, when none are known or
    when the CMake files changed (no bxbuild checks or install). Returns (step, target names)."""
    build_dir = os.path.join(ws, "build", pkg)
    if not os.path.isfile(os.path.join(build_dir, "CMakeCache.txt")):
        raise RuntimeError("%s is not configured; run the full gate (without --quick) once first." % build_dir)
    targets = makefile_test_targets(build_dir)
    makefile = os.path.join(build_dir, "Makefile")
    cmake_changed = not os.path.isfile(makefile) or newest_mtime(repo, CMAKE_SUFFIXES) > os.path.getmtime(makefile)
    cmd = [cmake_command(build_dir), "--build", build_dir, "--parallel", str(QUICK_JOBS)]
    if targets and not cmake_changed and not all_targets:
        for name in targets:
            cmd += ["--target", name]
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, env=env or bx_env(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, check=False)
    dt = time.perf_counter() - t0
    name = "build-tests" if "--target" in cmd else "build-all"
    if proc.returncode == 0 and "--target" not in cmd:
        targets = makefile_test_targets(build_dir)
    step = {"name": name, "returncode": proc.returncode, "elapsed_s": dt, "output": summarize_build_output(proc.stdout, proc.returncode)}
    if proc.returncode == 0 and not targets:
        step["output"].append("WARN: no unit_test_* target; this check only compiled the package")
    return step, targets


def find_newest(build_dir, name):
    """Most recently written file called `name` in build_dir (a target in a subdirectory builds there), or None."""
    best = None
    for root, dirs, files in os.walk(build_dir):
        dirs[:] = [d for d in dirs if d != "CMakeFiles"]
        if name in files:
            path = os.path.join(root, name)
            if best is None or os.path.getmtime(path) > os.path.getmtime(best):
                best = path
    return best


def stale_warning(exe, newest_src):
    """One WARN line when a test binary is older than the newest C/C++ source (it may miss the change)."""
    if newest_src and os.path.getmtime(exe) < newest_src:
        return ["WARN: binary older than the newest C/C++ source; use --quick to rebuild it"]
    return []


def run_shell_command(repo, cmd):
    """Run a fast test command in `repo` and return a step with the last lines of its output."""
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        cwd=repo,
        shell=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
        check=False,
    )
    lines = [l for l in proc.stdout.splitlines() if l.strip()]
    return {
        "name": "cmd:" + cmd.split()[0],
        "returncode": proc.returncode,
        "elapsed_s": time.perf_counter() - t0,
        "output": (lines[-3:] if proc.returncode == 0 else lines[-25:]) or ["(no output)"],
    }


def run_gate(
    pkg,
    ws,
    do_format=False,
    do_build=True,
    do_test=True,
    quick=False,
    worktree=None,
    extra_test_cmds=None,
    proc_root="/proc",
):
    """Run the checks in order and return their steps; a failed format, syntax or build step ends the run."""
    steps = []
    main_ws = ws
    if worktree:
        ws = os.path.abspath(worktree)
    repo = resolve_repo(ws, pkg)
    if not os.path.isdir(repo):
        raise RuntimeError("Package directory not found: %s" % repo)
    in_tree = bool(quick or worktree)
    if in_tree:
        do_build, do_test = False, True

    if do_build or in_tree:
        running = find_running_bxbuilds(proc_root=proc_root, ws=main_ws)
        if running:
            pids = ", ".join("%d (%s)" % (p, c) for p, c in running)
            raise RuntimeError("Another bxtool_build is running (%s); wait before building to protect build/bxmw." % pids)

    if worktree:
        configured = prepare_worktree(main_ws, ws, pkg)
        if configured is not None:
            steps.append(configured)
            if configured["returncode"] != 0:
                return steps

    if do_format:
        rc, out, dt = format_worktree(ws, pkg) if worktree else run_bx_alias(ws, "bxclangformat %s" % shlex.quote(pkg))
        lines = [l for l in out.splitlines() if l.strip()]
        steps.append({"name": "format", "returncode": rc, "elapsed_s": dt, "output": lines[-3:] if rc == 0 else lines[-20:]})
        if rc != 0:
            return steps

    # bxbuild runs the critical check before compiling every package but bxmw; quick leaves it to the full gate.
    syn = None if (quick or (do_build and pkg != "bxmw")) else run_syntax_check(ws, pkg)
    if syn is not None:
        steps.append(syn)
        if syn["returncode"] != 0:
            return steps

    if do_build:
        rc, out, dt = run_bx_alias(ws, "bxbuild %s" % shlex.quote(pkg))
        steps.append({"name": "build", "returncode": rc, "elapsed_s": dt, "output": summarize_build_output(out, rc)})
        if rc != 0:
            return steps

    build_dir = os.path.join(ws, "build", pkg)
    if in_tree:
        env = worktree_env(ws) if worktree else None
        built, targets = build_quick(ws, pkg, repo, all_targets=not quick, env=env)
        steps.append(built)
        if built["returncode"] != 0:
            return steps
        bins = []
        for name in targets:
            path = find_newest(build_dir, name)
            if path is None:
                steps.append({"name": name, "returncode": 1, "elapsed_s": 0.0, "output": ["built, but no binary found under %s" % build_dir]})
                return steps
            bins.append(path)
    else:
        bins = discover_gtest_binaries(ws, pkg) if do_test else []
    stale_after = newest_mtime(repo, CPP_EXTS) if (bins and not do_build and not in_tree) else 0.0

    if do_test:
        for exe in bins:
            t0 = time.perf_counter()
            proc = subprocess.run(
                [exe],
                cwd=build_dir,
                env=bx_env(),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=True,
                check=False,
            )
            dt = time.perf_counter() - t0
            steps.append({
                "name": os.path.basename(exe),
                "returncode": proc.returncode,
                "elapsed_s": dt,
                "output": stale_warning(exe, stale_after) + summarize_gtest_output(proc.stdout, proc.returncode),
            })
        for tdir in discover_python_test_dirs(repo):
            t0 = time.perf_counter()
            proc = subprocess.run(
                ["python3", "-m", "unittest", "discover", "-s", tdir],
                cwd=repo,
                env=bx_env(),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=True,
                check=False,
            )
            dt = time.perf_counter() - t0
            lines = [l for l in proc.stdout.splitlines() if l.strip()]
            steps.append({
                "name": "py:" + os.path.relpath(tdir, repo),
                "returncode": proc.returncode,
                "elapsed_s": dt,
                "output": lines[-2:] if proc.returncode == 0 else lines[-25:],
            })
        steps.extend(run_shell_command(repo, cmd) for cmd in extra_test_cmds or [])
    return steps


def main():
    parser = argparse.ArgumentParser(description="Check a zmq_ws package: full before merge, --quick per commit.")
    parser.add_argument("pkg", help="Package name under <ws>/src (e.g. ml_detector, vision, mission)")
    parser.add_argument("--ws", default=None, help="Workspace root (auto-detected from build/setup.sh if omitted)")
    parser.add_argument("--format", action="store_true", dest="do_format", help="Run bxclangformat <pkg> before syntax/build")
    parser.add_argument("--quick", action="store_true", help="Per-commit check: build only the test targets, run the tests; no bxbuild")
    parser.add_argument("--worktree", default=None, metavar="DIR", help="Task folder with src/<pkg> as a git worktree: build and test there, without touching the main build")
    parser.add_argument("--no-build", action="store_true", help="Skip bxbuild (run the tests only)")
    parser.add_argument("--no-test", action="store_true", help="Skip test binaries")
    parser.add_argument("--test-cmd", action="append", default=[], help="Extra fast test command to run in repo")
    args = parser.parse_args()
    if args.no_test and (args.quick or args.worktree):
        parser.error("--quick and --worktree run the tests; they can't be combined with --no-test")
    if args.no_build and args.worktree:
        parser.error("--worktree builds; it can't be combined with --no-build")

    ws = resolve_workspace(args.ws)
    if args.worktree and os.path.realpath(args.worktree) == os.path.realpath(ws):
        parser.error("--worktree is a task folder with src/<pkg>, not the workspace itself")
    try:
        steps = run_gate(
            args.pkg,
            ws,
            do_format=args.do_format,
            do_build=not args.no_build,
            do_test=not args.no_test,
            quick=args.quick,
            worktree=args.worktree,
            extra_test_cmds=args.test_cmd,
        )
    except (RuntimeError, ValueError) as exc:
        sys.stderr.write("ERROR: %s\n" % exc)
        return 2

    failed = any(s["returncode"] != 0 for s in steps)
    sys.stdout.write("WS: %s | PKG: %s\n" % (args.worktree or ws, args.pkg))
    for s in steps:
        tag = "PASS" if s["returncode"] == 0 else "FAIL (rc=%d)" % s["returncode"]
        sys.stdout.write("%s [%s, %.1fs]\n" % (s["name"].upper(), tag, s["elapsed_s"]))
        for line in s["output"]:
            sys.stdout.write("  %s\n" % line)
    sys.stdout.write("VEHICLE TOOLCHAIN [NOT CHECKED]: this PC's compiler is newer than the vehicles'\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
