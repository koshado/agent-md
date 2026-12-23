#!/usr/bin/env python3
import itertools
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
# Wrapper command -> its short options that take a separate value.
WRAPPER_VALUE_FLAGS = {
    "env": "uC", "exec": "a", "command": "", "nohup": "", "time": "fo", "nice": "n", "ionice": "cnp", "timeout": "sk",
    "setsid": "", "stdbuf": "ioe", "xargs": "InPLdasE", "sshpass": "pfdP",
}
SHELL_KEYWORDS = frozenset({"if", "then", "elif", "else", "while", "until", "do", "!", "{"})
ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
HEREDOC_RE = re.compile(r"<<-?\s*\\?(['\"]?)([^\s'\"<>|&;()`]+)\1")
SHELLS = frozenset({"bash", "sh", "zsh"})
CONTAINER_CMDS = frozenset({"docker", "podman", "kubectl"})
REDIRECT_RE = re.compile(r"^(?:\d*|&)(?:>>?|<)(.*)$")
SHELL_VALUE_FLAGS = frozenset({"-o", "+o", "-O", "+O", "--rcfile", "--init-file"})
COMMIT_BOOL_FLAGS = frozenset("aenqsv")

AMEND_REASON = "Never amend a commit; add a new one. To undo one: `git revert --no-commit <commit>`, then commit."

FALLBACK_CHECKS = (
    (re.compile(r"(?:^|[;&|\n])\s*sudo\b"), "Never run `sudo`; give the exact command to the user."),
    (re.compile(r"(?:^|[;&|\n])\s*rm\s+-[a-zA-Z]*[rR]"), "Never run recursive `rm`; give the exact command to the user."),
    (re.compile(r"(?:^|[;&|\n])\s*git\b[^;&|\n]*\bpush\b"), "Can't parse this push; run `git push origin <branch>` on its own."),
    (re.compile(r"(?:^|[;&|\n])\s*git\b[^;&|\n]*\breset\s+--hard\b"), "Never run `git reset --hard`; give the exact command to the user."),
    (re.compile(r"(?:^|[;&|\n])\s*git\b[^;&|\n]*\bcommit\b[^;&|\n]*\s--am(?:e|en|end)?\b"), AMEND_REASON),
)


def runs_shell(segment):
    """True if the segment's command is bash, sh, zsh or ssh, or starts a shell in a container."""
    try:
        tokens = strip_wrappers(shlex.split(segment))
    except ValueError:
        return True
    names = [t.rsplit("/", 1)[-1] for t in tokens]
    if names and names[0] in CONTAINER_CMDS:
        return any(name in SHELLS for name in names)
    return bool(names) and (names[0] in SHELLS or names[0] == "ssh")


def heredoc_end(cmd, start, delimiter):
    """Return (body end, position after the delimiter line) of a heredoc body, or None without a delimiter line."""
    pos = start
    while pos < len(cmd):
        stop = cmd.find("\n", pos)
        stop = len(cmd) if stop < 0 else stop
        if cmd[pos:stop].strip() == delimiter:
            return pos, stop
        pos = stop + 1
    return None


def split_segments(cmd):
    """Split a shell command on unquoted ;, &&, ||, |, newlines and parentheses. The inside of `$( )` and backquotes
    becomes segments of its own. A heredoc body is left out unless a shell in its pipeline reads it."""
    segments = []
    heredocs = []
    n = len(cmd)

    def scan(i, closer):
        """Collect segments from `i` up to the unquoted `closer`; return the position after it."""
        buf = []
        quote = None
        pipeline = [len(segments), None]

        def flush():
            segments.append("".join(buf))
            buf.clear()

        def end_pipeline():
            nonlocal pipeline
            flush()
            pipeline[1] = len(segments)
            pipeline = [len(segments), None]

        while i < n:
            ch = cmd[i]
            if cmd.startswith("\\\n", i) and quote != "'":
                i += 2
                continue
            if ch == "\\" and quote != "'":
                buf.append(cmd[i : i + 2])
                i += 2
                continue
            if cmd.startswith("$(", i) and quote != "'":
                end = scan(i + 2, ")")
                buf.append(cmd[i:end].replace("\\", "\\\\").replace('"', '\\"') if quote else "$()")
                i = end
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
            if ch == closer:
                end_pipeline()
                return i + 1
            if ch == "`":
                i = scan(i + 1, "`")
                buf.append("$()")
                continue
            if ch == "(":
                flush()
                i = scan(i + 1, ")")
                continue
            if cmd.startswith("<<<", i):
                buf.append("<<<")
                i += 3
                continue
            heredoc = HEREDOC_RE.match(cmd, i)
            if heredoc:
                heredocs.append((heredoc.group(2), pipeline))
                buf.append(heredoc.group(0))
                i = heredoc.end()
                continue
            if ch in ";\n)":
                end_pipeline()
                i += 1
                if ch == "\n":
                    pending = [(delimiter, segments[start:end]) for delimiter, (start, end) in heredocs]
                    heredocs.clear()
                    for delimiter, readers in pending:
                        end = heredoc_end(cmd, i, delimiter)
                        if end is None:
                            break
                        if any(runs_shell(s) for s in readers):
                            segments.extend(split_segments(cmd[i : end[0]]))
                        i = end[1]
                    pipeline = [len(segments), None]
                continue
            if ch in ("&", "|"):
                if cmd.startswith(ch * 2, i):
                    end_pipeline()
                    i += 2
                    continue
                if ch == "|":
                    flush()
                    i += 2 if cmd.startswith("|&", i) else 1
                    continue
                if cmd[i - 1 : i] not in (">", "<") and cmd[i + 1 : i + 2] != ">":
                    end_pipeline()
                    i += 1
                    continue
            buf.append(ch)
            i += 1
        end_pipeline()
        return n

    scan(0, None)
    return [s.strip() for s in segments if s.strip()]


def strip_wrappers(tokens):
    """Skip leading env assignments, shell keywords and command wrappers with their options."""
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if ENV_ASSIGN_RE.match(tok) or tok in SHELL_KEYWORDS:
            idx += 1
            continue
        wrapper = tok.rsplit("/", 1)[-1]
        if wrapper not in WRAPPER_VALUE_FLAGS:
            break
        idx += 1
        while idx < len(tokens) and tokens[idx].startswith("-"):
            opt = tokens[idx]
            if wrapper == "command" and opt in ("-v", "-V"):
                return []
            value_at = next((k for k, c in enumerate(opt) if k and c in WRAPPER_VALUE_FLAGS[wrapper]), None)
            idx += 2 if not opt.startswith("--") and value_at == len(opt) - 1 else 1
        if wrapper == "timeout":
            idx += 1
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
        if line.strip() == m.group(2):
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


def drop_redirections(args):
    """Return the args without shell redirections and their targets."""
    kept = []
    i = 0
    while i < len(args):
        m = REDIRECT_RE.match(args[i])
        if not m:
            kept.append(args[i])
        elif not m.group(1):
            i += 1
        i += 1
    return kept


def check_push(git_opts, sub_args):
    """Allow `git push <remote> <branch>` for a base or dev branch: no feature branch, refspec, config override or
    option other than -q/-v/-u."""
    if any(a == "-c" or a.startswith("-c") or a.startswith("--config-env") for a in git_opts):
        return "Push without `git -c` / `--config-env`: config can turn it into a force push."
    rest = [a for a in drop_redirections(sub_args) if a not in PUSH_SAFE_FLAGS]
    if any(a.startswith("-") for a in rest):
        return "Push allows only -q/-v/-u; give any other push command to the user."
    if any("$" in a or "`" in a for a in rest):
        return "Push the branch by its literal name, without `$` or backquotes: `git push origin <branch>`."
    if len(rest) != 2:
        return "Push names the remote and one branch: `git push origin <branch>`."
    ref = rest[1][len("refs/heads/") :] if rest[1].startswith("refs/heads/") else rest[1]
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
    if sub == "restore" and (has_short_flag(sub_args, ("S",)) or has_long_option(sub_args, "--staged")) and not (
        has_short_flag(sub_args, ("W",)) or has_long_option(sub_args, "--worktree", min_len=3)
    ):
        return None
    if sub in ("rebase", "clean", "restore", "filter-branch", "update-ref"):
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
    if sub == "branch" and has_short_flag(sub_args, ("f", "M", "C")):
        return "Never move or overwrite a branch (`git branch -f/-M/-C`); give the exact command to the user."
    if sub == "switch" and (
        has_short_flag(sub_args, ("f", "C")) or has_long_option(sub_args, "--discard-changes", "--force-create", min_len=4)
    ):
        return "Never run `git switch` with -f, -C or --discard-changes; give the exact command to the user."
    if sub == "pull" and (
        has_short_flag(sub_args, ("r",)) or any(a.startswith("--rebase") and a != "--rebase=false" for a in sub_args)
    ):
        return "Never pull with rebase; use `git fetch` and `git merge`."
    if sub == "worktree" and sub_args[:1] == ["remove"] and has_short_flag(sub_args, ("f",)):
        return "Never force-remove a worktree; give the exact command to the user."
    if sub == "stash" and sub_args and sub_args[0] in ("drop", "clear"):
        return "Never run `git stash %s`; give the exact command to the user." % (sub_args[0],)
    if sub == "commit":
        if has_long_option(sub_args, "--amend", min_len=4):
            return AMEND_REASON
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
    if cmd == "eval":
        return check_shell_string(" ".join(args))
    if cmd == "find":
        for i, a in enumerate(args):
            if a in ("-exec", "-execdir"):
                inner = itertools.takewhile(lambda t: t not in (";", "+"), args[i + 1 :])
                reason = check_command(" ".join(map(shlex.quote, inner)))
                if reason:
                    return reason
    if cmd in SHELLS:
        inner = extract_shell_c_command(args)
        if inner is not None:
            return check_shell_string(inner)
    return None


def check_shell_string(text):
    """Check a string that a shell runs, and the heredoc body it is read from."""
    body = unwrap_heredoc(text)
    return check_command(text) or (check_command(body) if body != text else None)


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
    try:
        reason = check_command(cmd)
    except RecursionError:
        reason = "Can't parse this command: it is nested too deeply."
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
