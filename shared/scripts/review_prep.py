#!/usr/bin/env python3
"""Deterministic change gate, static checker and objective review-tier classifier."""
import argparse
import ast
import json
import os
import re
import subprocess
import sys

TEST_PATH_RE = re.compile(
    r"(?:^|/)(?:tests?|spec|__tests__)/|(?:^|/)(?:test_[^/]+|[^/]+_test\.[^/]+)$",
    re.IGNORECASE,
)
HAZARD_HEADING_RE = re.compile(r"^#{1,6}\s+what can break\b", re.IGNORECASE)
CONVENTIONAL_RE = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)"
    r"(\([a-zA-Z0-9._/-]+\))?: (.+)$"
)
AI_ATTRIBUTION_RE = re.compile(r"\b(?:co-authored-by:|generated\s+with\b)", re.IGNORECASE)
VAGUE_VERBS = frozenset({"update", "improve", "enhance", "address"})

DOC_EXTS = (".md", ".txt", ".rst")
DOC_NAMES = frozenset({".gitignore", "license"})
AGENT_RULE_RE = re.compile(
    r"(?:^|/)(?:(?:claude|agents|gemini|skill|coding_rules)\.md$|(?:skills|agents|rules)/.*\.md$)", re.IGNORECASE
)
CPP_EXTS = (".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx")
HIGH_RISK_EXTS = (".fbs", ".cu", ".cuh", ".cmake")
HIGH_RISK_NAMES = frozenset({
    "bridge.yaml",
    "cmakelists.txt",
    "package.xml",
    "hooks.json",
    "settings.json",
    "model_config.json",
    "pytest.ini",
    "pyproject.toml",
})
HIGH_RISK_CODE_RE = re.compile(
    r"\b(?:std::(?:\w+_)?mutex|std::unique_lock|std::shared_lock|std::scoped_lock|std::lock_guard|std::condition_variable|"
    r"std::atomic|std::thread|pthread_|threading\.(?:Lock|RLock|Thread|Condition|Event)|multiprocessing|subprocess\.|os\.system|"
    r"shlex\.|PreToolUse|permissionDecision|"
    r"eval\(|exec\(|chmod|chown|dlopen|reinterpret_cast)\b"
)
DEBUG_LEFTOVER_RE = re.compile(
    r"\b(?:breakpoint\s*\(|pdb\.set_trace\s*\(|ipdb\.set_trace\s*\()|"
    r"(?:print|printf)\s*\(\s*f?['\"]DEBUG\b|std::cout\s*<<\s*\"DEBUG\b"
)
CONFLICT_MARKER_RE = re.compile(r"^(?:<{7}|>{7}|\|{7})(?: |$)")
TEST_WEAKEN_RE = re.compile(
    r"^\s*@\s*(?:unittest\.)?(?:skip(?:If|Unless)?|expectedFailure)\b|"
    r"\bpytest\.mark\.(?:skip(?:if)?|xfail)\b|"
    r"\b(?:skipTest|SkipTest|pytest\.(?:skip|xfail|importorskip))\s*\(|"
    r"\braise\s+(?:unittest\.)?SkipTest\b|"
    r"\bDISABLED_\w|\bGTEST_SKIP\b|"
    r"\b(?:time\.sleep|std::this_thread::sleep_for)\s*\("
)
BUILTIN_GENERICS = frozenset({"list", "dict", "tuple", "set", "frozenset", "type"})
SLOP_WORDS_RE = re.compile(
    r"\b(?:delve|foster|leverage|utilize|facilitate|empower|streamline|robust|"
    r"cutting-edge|game\s+changer|tapestry|realm|meticulous|intricate|paramount|"
    r"transformative|elevate|harness|seamless)\b",
    re.IGNORECASE,
)

CPP_SELF_MAX_LINES = 150
CPP_SELF_MAX_FILES = 4
CODE_SELF_MAX_LINES = 250
CODE_SELF_MAX_FILES = 6
UNTESTED_CPP_MAX_LINES = 25
UNTESTED_CODE_MAX_LINES = 50


def run_git(repo, *args, check=True):
    proc = subprocess.run(
        ["git", "-C", repo, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        check=False,
    )
    if check and proc.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (" ".join(args), proc.stderr.strip()))
    return proc.stdout, proc.returncode


def detect_base(repo, explicit_base):
    if explicit_base:
        return explicit_base
    for candidate in ("main", "master", "dev_stable", "dev_zmq"):
        _, rc = run_git(repo, "rev-parse", "--verify", "--quiet", candidate, check=False)
        if rc == 0:
            return candidate
    raise RuntimeError("Could not detect base branch; pass --base <branch>.")


def is_doc_path(path):
    low = path.lower()
    base = os.path.basename(low)
    return low.endswith(DOC_EXTS) or base in DOC_NAMES


def is_agent_rule_path(path):
    """True for markdown that agents follow: rules files, skills, agent prompts."""
    return bool(AGENT_RULE_RE.search(path))


def is_test_path(path):
    return bool(TEST_PATH_RE.search(path))


def is_cpp_path(path):
    return path.lower().endswith(CPP_EXTS)


def is_high_risk_path(path):
    low = path.lower()
    base = os.path.basename(low)
    return low.endswith(HIGH_RISK_EXTS) or base in HIGH_RISK_NAMES


def extract_hazard_section(lines):
    """Return normalized lines of the 'What can break' section, or None if absent."""
    start = None
    for idx, line in enumerate(lines):
        if start is None:
            if HAZARD_HEADING_RE.match(line):
                start = idx
        elif line.startswith("#"):
            return [l.rstrip("\r\n") for l in lines[start:idx]]
    if start is not None:
        return [l.rstrip("\r\n") for l in lines[start:]]
    return None


def what_can_break_touched(repo, merge_base, entries):
    """Return markdown files whose 'What can break' section was added, edited or dropped."""
    touched = []
    for status, old_path, new_path in entries:
        if not (old_path.lower().endswith(".md") or new_path.lower().endswith(".md")):
            continue
        if status[0] == "R":
            old_text, rc = run_git(repo, "show", "%s:%s" % (merge_base, old_path), check=False)
            old_sec = extract_hazard_section(old_text.splitlines()) if rc == 0 else None
            new_sec = None
            if new_path.lower().endswith(".md"):
                try:
                    with open(os.path.join(repo, new_path), encoding="utf-8", errors="replace") as f:
                        new_sec = extract_hazard_section(f.readlines())
                except OSError:
                    new_sec = None
            if old_sec != new_sec:
                touched.append("%s -> %s" % (old_path, new_path))
            continue
        diff, _ = run_git(repo, "diff", "-U0", merge_base, "--", new_path)
        if not diff:
            continue
        try:
            with open(os.path.join(repo, new_path), encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
        except OSError:
            lines = []
        section_start = None
        section_end = len(lines) + 1
        for idx, line in enumerate(lines, 1):
            if section_start is None:
                if HAZARD_HEADING_RE.match(line):
                    section_start = idx
            elif line.startswith("#"):
                section_end = idx
                break
        if section_start is None:
            if re.search(r"^-#{1,6}\s+what can break\b", diff, re.IGNORECASE | re.MULTILINE):
                touched.append(new_path)
            continue
        for m in re.finditer(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", diff, re.MULTILINE):
            start = int(m.group(1))
            count = int(m.group(2)) if m.group(2) is not None else 1
            end = start + max(count, 1) - 1
            if start < section_end and end >= section_start:
                touched.append(new_path)
                break
    return touched


def check_branch_commits(repo, merge_base):
    """Validate non-merge commit messages on merge_base..HEAD against rule 13."""
    out, _ = run_git(repo, "log", "--no-merges", "--format=%h%x1f%B%x1e", "%s..HEAD" % merge_base)
    errors = []
    for rec in out.split("\x1e"):
        rec = rec.strip()
        if not rec or "\x1f" not in rec:
            continue
        sha, body = rec.split("\x1f", 1)
        if AI_ATTRIBUTION_RE.search(body):
            errors.append("commit %s: contains AI attribution" % sha)
        subject = body.splitlines()[0].strip() if body.strip() else ""
        if not subject:
            continue
        if len(subject) > 50:
            errors.append("commit %s: subject %d chars (limit 50)" % (sha, len(subject)))
        if subject.endswith("."):
            errors.append("commit %s: subject ends with period" % sha)
        m = CONVENTIONAL_RE.match(subject)
        if not m:
            errors.append("commit %s: not Conventional Commits: %r" % (sha, subject))
            continue
        desc = m.group(3).lstrip()
        if desc and desc[0].isupper():
            errors.append("commit %s: uppercase after prefix: %r" % (sha, subject))
        if desc and desc.split()[0].lower() in VAGUE_VERBS:
            errors.append("commit %s: vague verb %r" % (sha, desc.split()[0]))
    return errors


def evaluated_annotations(tree):
    """Yield the annotations Python evaluates: signatures, and module or class variables, but not function locals."""
    stack = [(tree, False)]
    while stack:
        node, in_function = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            a = node.args
            for arg in a.posonlyargs + a.args + [a.vararg] + a.kwonlyargs + [a.kwarg]:
                if arg is not None and arg.annotation:
                    yield arg.annotation
            if node.returns:
                yield node.returns
            in_function = True
        elif isinstance(node, ast.ClassDef):
            in_function = False
        elif isinstance(node, ast.AnnAssign) and not in_function:
            yield node.annotation
        stack.extend((child, in_function) for child in ast.iter_child_nodes(node))


def check_python_file(repo, rel_path, py_target):
    """Check syntax and Python 3.8 compatibility on a changed .py file."""
    full = os.path.join(repo, rel_path)
    if not os.path.isfile(full):
        return []
    try:
        with open(full, encoding="utf-8", errors="replace") as f:
            src = f.read()
    except OSError:
        return []
    try:
        tree = ast.parse(src, filename=rel_path)
    except SyntaxError as exc:
        return ["%s:%s: Python syntax error: %s" % (rel_path, exc.lineno or 1, exc.msg)]
    if py_target >= (3, 10):
        return []
    errors = []
    has_future_ann = any(
        isinstance(n, ast.ImportFrom)
        and n.module == "__future__"
        and any(a.name == "annotations" for a in n.names)
        for n in tree.body
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ("removeprefix", "removesuffix"):
            errors.append("%s:%d: str.%s requires Python 3.9+" % (rel_path, node.lineno, node.attr))
        elif type(node).__name__ == "Match":
            errors.append("%s:%d: match statement requires Python 3.10+" % (rel_path, node.lineno))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "zip":
            if any(kw.arg == "strict" for kw in node.keywords):
                errors.append("%s:%d: zip(..., strict=) requires Python 3.10+" % (rel_path, node.lineno))
    if has_future_ann:
        return errors
    for ann in evaluated_annotations(tree):
        parts = list(ast.walk(ann))
        if any(isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.BitOr) for sub in parts):
            kind = "PEP 604 `|`"
        elif py_target < (3, 9) and any(
            isinstance(sub, ast.Subscript) and isinstance(sub.value, ast.Name) and sub.value.id in BUILTIN_GENERICS
            for sub in parts
        ):
            kind = "builtin generic"
        else:
            continue
        errors.append(
            "%s:%d: %s annotation without `from __future__ import annotations` crashes on Python 3.8"
            % (rel_path, ann.lineno, kind)
        )
    return errors


def parse_diff_lines(diff_text):
    """Return dict[path] -> (added_lines, removed_lines) from unified diff."""
    per_file = {}
    cur = None
    for line in diff_text.splitlines():
        if line.startswith("+++ b/"):
            cur = line[6:]
            per_file.setdefault(cur, ([], []))
        elif line.startswith("+++ /dev/null"):
            cur = None
        elif cur is None or line.startswith(("diff ", "index ", "--- ", "@@ ")):
            continue
        elif line.startswith("+"):
            per_file[cur][0].append(line[1:])
        elif line.startswith("-"):
            per_file[cur][1].append(line[1:])
    return per_file


def run_gate_command(repo, cmd):
    """Run a fast gate command and return a compact summary dict."""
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
    if proc.returncode == 0:
        summary = lines[-3:] if lines else ["(no output)"]
    else:
        summary = lines[-25:] if lines else ["(no output)"]
    return {"command": cmd, "returncode": proc.returncode, "output": summary}


def parse_py_target(val):
    parts = val.split(".")
    return (int(parts[0]), int(parts[1]) if len(parts) > 1 else 0)


def collect(repo, base=None, py_target=(3, 8), gate_cmds=None):
    base_branch = detect_base(repo, base)
    merge_base, _ = run_git(repo, "merge-base", base_branch, "HEAD")
    merge_base = merge_base.strip()
    branch, _ = run_git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    branch = branch.strip()
    name_status, _ = run_git(repo, "diff", "--name-status", merge_base)

    entries = []
    changed = []
    entry_labels = []
    for line in name_status.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        status = parts[0]
        old_path = parts[1]
        new_path = parts[-1]
        entries.append((status, old_path, new_path))
        entry_label = "%s %s -> %s" % (status, old_path, new_path) if len(parts) >= 3 else "%s %s" % (status, new_path)
        changed.append(entry_label)
        entry_labels.append(entry_label)

    porcelain, _ = run_git(repo, "status", "--porcelain", "--untracked-files=all")
    untracked = [line[3:] for line in porcelain.splitlines() if line.startswith("?? ")]

    hazard_edits = what_can_break_touched(repo, merge_base, entries)

    diff_text, _ = run_git(repo, "diff", "-U0", merge_base)
    diff_lines = parse_diff_lines(diff_text)
    for u in untracked:
        full = os.path.join(repo, u)
        if os.path.isfile(full):
            try:
                with open(full, encoding="utf-8", errors="replace") as f:
                    diff_lines[u] = ([l.rstrip("\r\n") for l in f.readlines()], [])
            except OSError:
                pass

    modified_tests = []
    touched_test_files = set()
    for (status, old_path, new_path), entry_label in zip(entries, entry_labels):
        if is_test_path(old_path) or is_test_path(new_path):
            if status[0] != "D" and is_test_path(new_path):
                touched_test_files.add(new_path)
            if status[0] in ("D", "R", "T"):
                modified_tests.append(entry_label)
            elif status[0] == "M":
                added, removed = diff_lines.get(new_path, ([], []))
                if any(l.strip() for l in removed) or any(TEST_WEAKEN_RE.search(l) for l in added):
                    modified_tests.append(entry_label)
    for u in untracked:
        if is_test_path(u):
            touched_test_files.add(u)

    static_errors = check_branch_commits(repo, merge_base)
    static_warnings = []
    high_risk_hits = []
    cpp_files = set()
    cpp_lines = 0
    code_files = set()
    code_lines = 0
    all_touched = set(new_path for _, _, new_path in entries) | set(untracked)
    agent_rules_touched = any(is_agent_rule_path(p) for p in all_touched | set(old_path for _, old_path, _ in entries))

    for status, old_path, new_path in entries:
        if is_high_risk_path(old_path) and old_path != new_path:
            high_risk_hits.append("high-risk file renamed: %s -> %s" % (old_path, new_path))

    for path in sorted(all_touched):
        added, removed = diff_lines.get(path, ([], []))
        if is_high_risk_path(path):
            high_risk_hits.append("high-risk file: %s" % path)
        if path.lower().endswith(".py"):
            static_errors.extend(check_python_file(repo, path, py_target))
        if path.lower().endswith(".md") and not path.endswith("no-ai-slop/SKILL.md"):
            for line in added:
                m = SLOP_WORDS_RE.search(line)
                if m:
                    static_warnings.append("%s: banned slop word %r" % (path, m.group(0)))
                    break
        if any(CONFLICT_MARKER_RE.match(line) for line in added):
            static_errors.append("%s: merge conflict marker in added line" % path)
        if path in touched_test_files:
            for line in added:
                m = TEST_WEAKEN_RE.search(line)
                if m:
                    static_errors.append("%s: added test skip/sleep %r" % (path, m.group(0).strip()))
                    break
        if is_doc_path(path) or is_test_path(path):
            continue
        non_blank = sum(1 for l in added if l.strip()) + sum(1 for l in removed if l.strip())
        if non_blank > 0:
            code_files.add(path)
            code_lines += non_blank
            if is_cpp_path(path):
                cpp_files.add(path)
                cpp_lines += non_blank
        for line in added:
            if DEBUG_LEFTOVER_RE.search(line):
                static_errors.append("%s: debug leftover in added line" % path)
                break
        if not path.endswith("review_prep.py"):
            for line in added:
                m = HIGH_RISK_CODE_RE.search(line)
                if m:
                    high_risk_hits.append("high-risk primitive %r in %s" % (m.group(0), path))
                    break
        else:
            high_risk_hits.append("high-risk file: %s" % path)

    tier_reasons = []
    if modified_tests:
        tier_reasons.append("existing tests modified")
    if hazard_edits:
        tier_reasons.append("'What can break' section edited")
    tier_reasons.extend(high_risk_hits)
    if cpp_lines > CPP_SELF_MAX_LINES or len(cpp_files) > CPP_SELF_MAX_FILES:
        tier_reasons.append("C/C++ diff %d lines / %d files (cap %d/%d)" % (cpp_lines, len(cpp_files), CPP_SELF_MAX_LINES, CPP_SELF_MAX_FILES))
    if code_lines > CODE_SELF_MAX_LINES or len(code_files) > CODE_SELF_MAX_FILES:
        tier_reasons.append("code diff %d lines / %d files (cap %d/%d)" % (code_lines, len(code_files), CODE_SELF_MAX_LINES, CODE_SELF_MAX_FILES))
    if not touched_test_files:
        if cpp_lines > UNTESTED_CPP_MAX_LINES:
            tier_reasons.append("%d non-test C/C++ lines with no tests added/updated" % cpp_lines)
        elif code_lines > UNTESTED_CODE_MAX_LINES:
            tier_reasons.append("%d non-test code lines with no tests added/updated" % code_lines)

    if tier_reasons:
        review_tier = "DIFF_REVIEWER"
        high_effort = bool(
            modified_tests
            or hazard_edits
            or high_risk_hits
            or cpp_lines > 0
            or code_lines > CODE_SELF_MAX_LINES
        )
        review_effort = "high" if high_effort else "medium"
    elif (
        not code_files
        and not touched_test_files
        and not agent_rules_touched
        and all(is_doc_path(p) for p in all_touched)
    ):
        review_tier = "SKIP"
        review_effort = None
    else:
        review_tier = "SELF"
        review_effort = None

    gate_results = [run_gate_command(repo, cmd) for cmd in (gate_cmds or [])]

    return {
        "repo": repo,
        "branch": branch,
        "base": base_branch,
        "merge_base": merge_base,
        "review_tier": review_tier,
        "review_effort": review_effort,
        "tier_reasons": tier_reasons,
        "existing_tests_modified": bool(modified_tests),
        "modified_test_paths": modified_tests,
        "what_can_break_modified": hazard_edits,
        "code_lines": code_lines,
        "code_files": sorted(code_files),
        "static_errors": static_errors,
        "static_warnings": static_warnings,
        "gate_results": gate_results,
        "changed_files": changed,
        "untracked_files": untracked,
    }


def main():
    parser = argparse.ArgumentParser(description="Deterministic change gate, static checker and review-tier classifier.")
    parser.add_argument("repo", help="Path to git repository")
    parser.add_argument("--base", default=None, help="Base branch (auto-detected if omitted)")
    parser.add_argument("--gate", action="append", default=[], help="Fast gate command to run in repo (repeatable)")
    parser.add_argument("--py-target", default="3.8", help="Target Python version for compat checks (default 3.8)")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    args = parser.parse_args()
    try:
        info = collect(args.repo, args.base, parse_py_target(args.py_target), args.gate)
    except (RuntimeError, ValueError) as exc:
        sys.stderr.write(str(exc) + "\n")
        return 1

    failed = bool(info["static_errors"]) or any(g["returncode"] != 0 for g in info["gate_results"])
    if args.as_json:
        sys.stdout.write(json.dumps(info, indent=2) + "\n")
        return 1 if failed else 0

    sys.stdout.write("REPO: %s\n" % info["repo"])
    sys.stdout.write("BRANCH: %s (base %s, merge-base %s)\n" % (info["branch"], info["base"], info["merge_base"][:8]))
    sys.stdout.write("REVIEW_TIER: %s\n" % info["review_tier"])
    if info["review_effort"]:
        sys.stdout.write("REVIEW_EFFORT: %s\n" % info["review_effort"])
    if info["tier_reasons"]:
        sys.stdout.write("TIER_REASONS: %s\n" % "; ".join(info["tier_reasons"]))
    sys.stdout.write("EXISTING_TESTS_MODIFIED: %s\n" % ("true" if info["existing_tests_modified"] else "false"))
    if info["modified_test_paths"]:
        sys.stdout.write("MODIFIED_TESTS: %s\n" % ", ".join(info["modified_test_paths"]))
    if info["what_can_break_modified"]:
        sys.stdout.write("WHAT_CAN_BREAK_MODIFIED: %s\n" % ", ".join(info["what_can_break_modified"]))
    sys.stdout.write("STATIC_CHECKS: %s\n" % ("FAIL" if info["static_errors"] else "PASS"))
    for err in info["static_errors"]:
        sys.stdout.write("  ERROR: %s\n" % err)
    for warn in info["static_warnings"]:
        sys.stdout.write("  WARN: %s\n" % warn)
    for g in info["gate_results"]:
        status = "PASS" if g["returncode"] == 0 else "FAIL (rc=%d)" % g["returncode"]
        sys.stdout.write("GATE [%s]: %s\n" % (status, g["command"]))
        for line in g["output"]:
            sys.stdout.write("  %s\n" % line)
    sys.stdout.write("CHANGED (%d): %s\n" % (len(info["changed_files"]), ", ".join(info["changed_files"]) or "none"))
    sys.stdout.write("UNTRACKED (%d): %s\n" % (len(info["untracked_files"]), ", ".join(info["untracked_files"]) or "none"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
