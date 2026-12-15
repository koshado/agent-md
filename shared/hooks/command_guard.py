#!/usr/bin/env python3
import json
import re
import shlex
import sys

CONVENTIONAL_RE = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)"
    r"(\([a-zA-Z0-9._/-]+\))?: (.+)$"
)
AI_ATTRIBUTION_RE = re.compile(r"\b(?:co-authored-by:|generated\s+with\b)", re.IGNORECASE)
VAGUE_VERBS = frozenset({"update", "improve", "enhance", "address"})
GIT_VALUE_FLAGS = frozenset({"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env"})
WRAPPER_CMDS = frozenset({"env", "exec", "command", "nohup"})
ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
HEREDOC_RE = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?")
SHELLS = frozenset({"bash", "sh", "zsh"})
SHELL_VALUE_FLAGS = frozenset({"-o", "+o", "-O", "+O", "--rcfile", "--init-file"})
COMMIT_BOOL_FLAGS = frozenset("aenqsv")

FALLBACK_CHECKS = (
    (re.compile(r"(?:^|[;&|\n])\s*sudo\b"), "Never run `sudo`; give the exact command to the user."),
    (re.compile(r"(?:^|[;&|\n])\s*rm\s+-[a-zA-Z]*[rR]"), "Never run recursive `rm`; give the exact command to the user."),
    (re.compile(r"(?:^|[;&|\n])\s*git\b[^;&|\n]*\bpush\b"), "Can't parse this push; run `git push origin <branch>` on its own."),
    (re.compile(r"(?:^|[;&|\n])\s*git\b[^;&|\n]*\breset\s+--hard\b"), "Never run `git reset --hard`; give the exact command to the user."),
)


def split_segments(cmd):
    """Split a shell command on unquoted ;, &&, ||, | and newlines."""
    segments = []
    buf = []
    quote = None
    escaped = False
    i = 0
    n = len(cmd)
    while i < n:
        ch = cmd[i]
        if escaped:
            buf.append(ch)
            escaped = False
            i += 1
            continue
        if ch == "\\" and quote != "'":
            buf.append(ch)
            escaped = True
            i += 1
            continue
        if quote:
            if ch == quote:
                quote = None
            buf.append(ch)
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch in (";", "\n"):
            segments.append("".join(buf))
            buf = []
            i += 1
            continue
        if ch in ("&", "|"):
            if i + 1 < n and cmd[i + 1] == ch:
                segments.append("".join(buf))
                buf = []
                i += 2
                continue
            if ch == "|":
                segments.append("".join(buf))
                buf = []
                i += 2 if (i + 1 < n and cmd[i + 1] == "&") else 1
                continue
            prev = cmd[i - 1] if i > 0 else ""
            nxt = cmd[i + 1] if i + 1 < n else ""
            if prev not in (">", "<") and nxt != ">":
                segments.append("".join(buf))
                buf = []
                i += 1
                continue
        buf.append(ch)
        i += 1
    if buf:
        segments.append("".join(buf))
    return [s.strip() for s in segments if s.strip()]


def strip_wrappers(tokens):
    """Skip leading env assignments and benign command wrappers."""
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if ENV_ASSIGN_RE.match(tok):
            idx += 1
            continue
        if tok in WRAPPER_CMDS:
            idx += 1
            continue
        if tok == "timeout" and idx + 1 < len(tokens):
            idx += 2
            continue
        break
    return tokens[idx:]


def parse_git_subcommand(args):
    """Return (subcommand, subcommand_args) after skipping git global options."""
    i = 0
    while i < len(args):
        a = args[i]
        if a in GIT_VALUE_FLAGS:
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        return a, args[i + 1 :]
    return None, []


def has_short_flag(args, chars):
    """True if any short flag before `--` contains one of `chars`."""
    for a in args:
        if a == "--":
            break
        if a.startswith("-") and not a.startswith("--") and len(a) > 1:
            if any(c in a[1:] for c in chars):
                return True
    return False


def has_long_option(args, *options, min_len=5):
    """True if an arg before `--` is one of `options` or an abbreviation git accepts (`min_len`+ chars)."""
    for a in args:
        if a == "--":
            break
        name = a.split("=", 1)[0]
        if len(name) >= min_len and any(opt.startswith(name) for opt in options):
            return True
    return False


def unwrap_heredoc(msg):
    """Return the body of a `$(cat <<EOF ... EOF)` message, the message itself, or None if unreadable."""
    if not msg.lstrip().startswith("$("):
        return msg
    lines = msg.splitlines()
    m = HEREDOC_RE.search(lines[0])
    if not m:
        return None
    body = []
    for line in lines[1:]:
        if line.strip() == m.group(1):
            return "\n".join(body)
        body.append(line)
    return None


def check_commit_messages(sub_args):
    """Enforce CLAUDE.md rule 13 on inline `-m` commit messages."""
    messages = []
    i = 0
    while i < len(sub_args):
        a = sub_args[i]
        if a == "--message" and i + 1 < len(sub_args):
            messages.append(sub_args[i + 1])
            i += 2
            continue
        if a.startswith("--message="):
            messages.append(a[len("--message=") :])
        elif a.startswith("-") and not a.startswith("--") and "m" in a[1:]:
            # Short flags may be combined (`-am`); only boolean flags may precede `m`.
            pos = a.index("m", 1)
            if set(a[1:pos]) <= COMMIT_BOOL_FLAGS:
                if pos + 1 < len(a):
                    messages.append(a[pos + 1 :])
                elif i + 1 < len(sub_args):
                    messages.append(sub_args[i + 1])
                    i += 2
                    continue
        i += 1
    if not messages:
        return None
    messages = [unwrap_heredoc(m) for m in messages]
    if any(m is None for m in messages):
        return None
    full_msg = "\n\n".join(messages)
    if AI_ATTRIBUTION_RE.search(full_msg):
        return "Commit message must not contain AI attribution (`Co-Authored-By` or `Generated with`)."
    subject = messages[0].splitlines()[0].strip() if messages[0].strip() else ""
    if not subject:
        return None
    if len(subject) > 50:
        return "Commit subject is %d chars (limit 50): %r" % (len(subject), subject)
    if subject.endswith("."):
        return "Commit subject must not end with a period: %r" % (subject,)
    m = CONVENTIONAL_RE.match(subject)
    if not m:
        return "Commit subject must use Conventional Commits `type(scope): subject`: %r" % (subject,)
    desc = m.group(3).lstrip()
    if desc[0].isupper():
        return "Commit subject must be lowercase after the prefix: %r" % (subject,)
    first_word = desc.split()[0].lower()
    if first_word in VAGUE_VERBS:
        return "Commit subject uses vague verb %r; name the specific change instead." % (first_word,)
    return None


PUSH_SAFE_FLAGS = frozenset({"-q", "--quiet", "-v", "--verbose", "-u", "--set-upstream"})
FEATURE_BRANCH_RE = re.compile(r"^(?:feat|fix|docs|chore|refactor|test|perf|build|ci|style|revert)/")
PUSH_CONFIG_KEY_RE = re.compile(r"^remote\..+\.(?:push|mirror)$", re.IGNORECASE)


def check_push(git_opts, sub_args):
    """Allow `git push <remote> <branch>` for a base or dev branch: no feature branch, refspec, config override or
    option other than -q/-v/-u."""
    if any(a == "-c" or a.startswith("-c") or a.startswith("--config-env") for a in git_opts):
        return "Push without `git -c` / `--config-env`: config can turn it into a force push."
    rest = [a for a in sub_args if a not in PUSH_SAFE_FLAGS]
    if any(a.startswith("-") for a in rest):
        return "Push allows only -q/-v/-u; give any other push command to the user."
    if len(rest) != 2:
        return "Push names the remote and one branch: `git push origin <branch>`."
    ref = rest[1]
    if ":" in ref or ref.startswith("+") or "*" in ref:
        return "Push a branch by name, never a `:`, `+` or `*` refspec; give the exact command to the user."
    if ref == "HEAD" or FEATURE_BRANCH_RE.match(ref):
        return "Never push a feature branch (or HEAD); push the base after merge-back."
    return None


def check_git(args):
    sub, sub_args = parse_git_subcommand(args)
    if not sub:
        return None
    if any(a in ("--force", "--force-with-lease") for a in args):
        return "Never run git with `--force`; give the exact command to the user."
    if sub == "push":
        return check_push(args[: len(args) - len(sub_args) - 1], sub_args)
    if sub == "config" and any(PUSH_CONFIG_KEY_RE.match(a) for a in sub_args):
        return "Never set remote.*.push or remote.*.mirror; give the exact command to the user."
    if sub == "restore" and "--staged" in sub_args and not any(a in ("--worktree", "-W") for a in sub_args):
        return None
    if sub in ("rebase", "clean", "restore"):
        return "Never run `git %s`; give the exact command to the user." % (sub,)
    if sub == "checkout":
        return "Never run `git checkout`; use `git switch` for branches and never overwrite files."
    if sub == "reset" and "--hard" in sub_args:
        return "Never run `git reset --hard`; give the exact command to the user."
    if sub == "branch" and (has_long_option(sub_args, "--delete", min_len=3) or has_short_flag(sub_args, ("d", "D"))):
        # -d refuses an unmerged branch, so only force (-D, -f) and remote-tracking (-r) deletes stay the user's.
        if has_short_flag(sub_args, ("D", "f", "r")) or has_long_option(sub_args, "--force", "--remotes"):
            return "Never force-delete branches (`git branch -D`); give the exact command to the user."
        return None
    if sub == "stash" and sub_args and sub_args[0] in ("drop", "clear"):
        return "Never run `git stash %s`; give the exact command to the user." % (sub_args[0],)
    if sub == "commit":
        return check_commit_messages(sub_args)
    return None


def extract_shell_c_command(args):
    """Return the command string passed to `bash/sh/zsh -c`, or None."""
    saw_c = False
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("--", "-"):
            return args[i + 1] if saw_c and i + 1 < len(args) else None
        if a in SHELL_VALUE_FLAGS:
            i += 2
            continue
        if a.startswith("--"):
            i += 1
            continue
        if a.startswith(("-", "+")) and len(a) > 1:
            if a.startswith("-") and "c" in a[1:]:
                saw_c = True
            i += 2 if a[-1] in ("o", "O") else 1
            continue
        return a if saw_c else None
    return None


def check_segment(segment):
    try:
        tokens = shlex.split(segment)
    except ValueError:
        for pat, reason in FALLBACK_CHECKS:
            if pat.search(segment):
                return reason
        return None
    stripped = strip_wrappers(tokens)
    env_prefix = tokens[: len(tokens) - len(stripped)]
    tokens = stripped
    if not tokens:
        return None
    if any(ENV_ASSIGN_RE.match(t) and t.startswith("GIT_CONFIG") for t in env_prefix):
        return "Never set GIT_CONFIG* variables for a command; they can turn a push into a force push."
    cmd = tokens[0].rsplit("/", 1)[-1]
    args = tokens[1:]
    if cmd == "sudo":
        return "Never run `sudo`; give the exact command to the user."
    if cmd == "dd":
        return "Never run `dd`; give the exact command to the user."
    if cmd == "mkfs" or cmd.startswith("mkfs."):
        return "Never run `%s`; give the exact command to the user." % (cmd,)
    if cmd == "rm" and ("--recursive" in args or has_short_flag(args, ("r", "R"))):
        return "Never run recursive `rm`; give the exact command to the user."
    if cmd == "export" and any(a.startswith("GIT_CONFIG") for a in args):
        return "Never export GIT_CONFIG* variables; they can turn a push into a force push."
    if cmd == "git":
        return check_git(args)
    if cmd in SHELLS:
        inner = extract_shell_c_command(args)
        if inner is not None:
            return check_command(inner)
    return None


def check_command(cmd):
    if not isinstance(cmd, str) or not cmd.strip():
        return None
    for seg in split_segments(cmd):
        reason = check_segment(seg)
        if reason:
            return reason
    return None


def evaluate(payload):
    is_agy = "hookEventName" in payload
    if is_agy:
        if payload.get("hookEventName") != "PreToolUse":
            return {}
        tc = payload.get("toolCall")
        if not isinstance(tc, dict) or tc.get("name") != "run_command":
            return {"decision": "allow"}
        args = tc.get("args")
        cmd = (args.get("CommandLine") or args.get("commandLine")) if isinstance(args, dict) else None
    else:
        if payload.get("hook_event_name") != "PreToolUse":
            return {}
        if payload.get("tool_name") != "Bash":
            return {}
        tool_input = payload.get("tool_input")
        cmd = tool_input.get("command") if isinstance(tool_input, dict) else None
    reason = check_command(cmd)
    if not reason:
        # AGY PreToolUse requires an explicit decision (empty {} denies); Claude Code treats {} as pass-through.
        return {"decision": "allow"} if is_agy else {}
    if is_agy:
        return {"decision": "deny", "reason": reason}
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = {}
    out = evaluate(payload) if isinstance(payload, dict) else {}
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    main()
