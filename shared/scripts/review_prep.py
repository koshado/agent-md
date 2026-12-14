#!/usr/bin/env python3
"""Gather merge-base, test-modification flag, doc hazard edits and untracked files for review."""
import argparse
import json
import re
import subprocess
import sys

TEST_PATH_RE = re.compile(
    r"(?:^|/)(?:tests?|spec|__tests__)/|(?:^|/)(?:test_[^/]+|[^/]+_test\.[^/]+|CMakeLists\.txt|pytest\.ini|pyproject\.toml)$",
    re.IGNORECASE,
)
HAZARD_HEADING_RE = re.compile(r"^#{1,6}\s+what can break\b", re.IGNORECASE)


def run_git(repo, *args):
    proc = subprocess.run(
        ["git", "-C", repo, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("git %s failed: %s" % (" ".join(args), proc.stderr.strip()))
    return proc.stdout


def detect_base(repo, explicit_base):
    if explicit_base:
        return explicit_base
    for candidate in ("main", "master", "dev_stable", "dev_zmq"):
        proc = subprocess.run(
            ["git", "-C", repo, "rev-parse", "--verify", "--quiet", candidate],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            check=False,
        )
        if proc.returncode == 0:
            return candidate
    raise RuntimeError("Could not detect base branch; pass --base <branch>.")


def what_can_break_touched(repo, merge_base, md_paths):
    """Return markdown files whose 'What can break' section has diff hunks."""
    touched = []
    for path in md_paths:
        diff = run_git(repo, "diff", "-U0", merge_base, "--", path)
        if not diff:
            continue
        try:
            with open("%s/%s" % (repo.rstrip("/"), path), encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
        except OSError:
            if re.search(r"^-#{1,6}\s+what can break\b", diff, re.IGNORECASE | re.MULTILINE):
                touched.append(path)
            continue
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
                touched.append(path)
            continue
        for m in re.finditer(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", diff, re.MULTILINE):
            start = int(m.group(1))
            count = int(m.group(2)) if m.group(2) is not None else 1
            end = start + max(count, 1) - 1
            if start < section_end and end >= section_start:
                touched.append(path)
                break
    return touched


def collect(repo, base=None):
    base_branch = detect_base(repo, base)
    merge_base = run_git(repo, "merge-base", base_branch, "HEAD").strip()
    branch = run_git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    name_status = run_git(repo, "diff", "--name-status", merge_base)
    changed = []
    modified_tests = []
    md_files = []
    for line in name_status.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        status = parts[0]
        path = parts[-1]
        changed.append("%s %s" % (status, path))
        if status[0] in ("M", "D", "R") and any(TEST_PATH_RE.search(p) for p in parts[1:]):
            modified_tests.append("%s %s" % (status, path))
        if path.lower().endswith(".md"):
            md_files.append(path)
    porcelain = run_git(repo, "status", "--porcelain")
    untracked = [line[3:] for line in porcelain.splitlines() if line.startswith("?? ")]
    hazard_edits = what_can_break_touched(repo, merge_base, md_files)
    return {
        "repo": repo,
        "branch": branch,
        "base": base_branch,
        "merge_base": merge_base,
        "existing_tests_modified": bool(modified_tests),
        "modified_test_paths": modified_tests,
        "what_can_break_modified": hazard_edits,
        "changed_files": changed,
        "untracked_files": untracked,
    }


def main():
    parser = argparse.ArgumentParser(description="Collect deterministic review-prep facts for a git repo.")
    parser.add_argument("repo", help="Path to git repository")
    parser.add_argument("--base", default=None, help="Base branch (auto-detected if omitted)")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    args = parser.parse_args()
    try:
        info = collect(args.repo, args.base)
    except RuntimeError as exc:
        sys.stderr.write(str(exc) + "\n")
        return 1
    if args.as_json:
        sys.stdout.write(json.dumps(info, indent=2) + "\n")
        return 0
    sys.stdout.write("REPO: %s\n" % info["repo"])
    sys.stdout.write("BRANCH: %s (base %s, merge-base %s)\n" % (info["branch"], info["base"], info["merge_base"][:8]))
    sys.stdout.write("EXISTING_TESTS_MODIFIED: %s\n" % ("true" if info["existing_tests_modified"] else "false"))
    if info["modified_test_paths"]:
        sys.stdout.write("MODIFIED_TESTS: %s\n" % ", ".join(info["modified_test_paths"]))
    if info["what_can_break_modified"]:
        sys.stdout.write("WHAT_CAN_BREAK_MODIFIED: %s\n" % ", ".join(info["what_can_break_modified"]))
    sys.stdout.write("CHANGED (%d): %s\n" % (len(info["changed_files"]), ", ".join(info["changed_files"]) or "none"))
    sys.stdout.write("UNTRACKED (%d): %s\n" % (len(info["untracked_files"]), ", ".join(info["untracked_files"]) or "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
