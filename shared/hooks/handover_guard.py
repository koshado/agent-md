#!/usr/bin/env python3
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

SOFT_LIMIT = 400000
HARD_LIMIT = 600000
IDLE_TOKENS = 150000
IDLE_SECONDS = 3600  # prompt-cache lifetime in this setup
CACHE_WRITE_USD_PER_M = 8.0  # Opus 5.5 one-hour cache write, $/M tokens
IDLE_STATE_DIR = os.path.join(tempfile.gettempdir(), "handover_guard")
JOB_NOTICE_PREFIX = "<task-notification>"  # how Claude Code starts the prompt it sends when a background job ends
CHUNK_SIZE = 262144
HANDOVER_MARKER = "md_files/handover/"
WRITE_TOOLS = ("Write", "Edit", "write_file", "edit_file")
SHELL_TOOLS = ("Bash", "run_command")
PATH_KEYS = ("file_path", "path", "Path", "TargetFile")
CMD_KEYS = ("command", "CommandLine")
SHELL_WRITE_RE = re.compile(r"(?:>>?|\btee\b(?:\s+-a)?)\s*[\\\"']*[^\s\\\"']*md_files/handover/")
ISO_TS_RE = re.compile(
    r"\A([0-9]{4})-([0-9]{2})-([0-9]{2})[T ]([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]+))?(?:([Zz])|([+-])([0-9]{2})(?::?([0-9]{2}))?)?\Z"
)


def to_int(val):
    if isinstance(val, bool) or val is None:
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def read_tail_lines(path):
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        pos = f.tell()
        carry = b""
        while pos > 0:
            step = min(CHUNK_SIZE, pos)
            pos -= step
            f.seek(pos)
            chunk = f.read(step) + carry
            lines = chunk.split(b"\n")
            carry = lines[0]
            for raw in reversed(lines[1:]):
                if raw.strip():
                    yield raw
        if carry.strip():
            yield carry


def parse_epoch(stamp):
    if not isinstance(stamp, str):
        return None
    # Parse explicitly so Python 3.8 and 3.11 accept the same ISO-8601 fractional/offset forms
    m = ISO_TS_RE.match(stamp)
    if not m:
        return None
    yr, mo, dy, hr, mn, sc = (int(m.group(i)) for i in range(1, 7))
    us = int((m.group(7) + "000000")[:6]) if m.group(7) else 0
    tz = None
    if m.group(8):
        tz = timezone.utc
    elif m.group(9):
        oh, om = int(m.group(10)), int(m.group(11) or 0)
        if oh > 23 or om > 59:
            return None
        delta = timedelta(hours=oh, minutes=om)
        tz = timezone(-delta if m.group(9) == "-" else delta)
    try:
        return datetime(yr, mo, dy, hr, mn, sc, us, tzinfo=tz).timestamp()
    except ValueError:
        return None


def extract_tokens(obj):
    t = obj.get("type")
    if t == "PLANNER_RESPONSE":
        total = (to_int(obj.get("input_tokens")) or 0) + (to_int(obj.get("cache_read_tokens")) or 0)
        if total > 0:
            return total
    if t == "assistant" and not obj.get("isSidechain"):
        msg = obj.get("message")
        usage = msg.get("usage") if isinstance(msg, dict) else None
        if isinstance(usage, dict):
            vals = (
                to_int(usage.get("input_tokens")),
                to_int(usage.get("cache_read_input_tokens")),
                to_int(usage.get("cache_creation_input_tokens")),
            )
            total = sum(v or 0 for v in vals)
            if total > 0:  # stand-in replies (model "<synthetic>", e.g. usage-limit notices) record 0 tokens
                return total
    return None


def is_handover_write_call(name, mapping):
    if not isinstance(mapping, dict):
        return False
    if name in WRITE_TOOLS:
        return any(isinstance(mapping.get(k), str) and HANDOVER_MARKER in mapping.get(k) for k in PATH_KEYS)
    if name in SHELL_TOOLS:
        return any(isinstance(mapping.get(k), str) and SHELL_WRITE_RE.search(mapping.get(k)) for k in CMD_KEYS)
    return False


def wrote_handover(obj):
    t = obj.get("type")
    if t == "PLANNER_RESPONSE":
        calls = obj.get("tool_calls")
        if isinstance(calls, list):
            for tc in calls:
                if isinstance(tc, dict) and is_handover_write_call(tc.get("name"), tc.get("args")):
                    return True
    if t == "assistant" and not obj.get("isSidechain"):
        msg = obj.get("message")
        content = msg.get("content") if isinstance(msg, dict) else None
        if isinstance(content, list):
            for block in content:
                if (
                    isinstance(block, dict)
                    and block.get("type") == "tool_use"
                    and is_handover_write_call(block.get("name"), block.get("input"))
                ):
                    return True
    return False


def is_agy_user_turn(last_type, last_source):
    return last_type == "USER_INPUT" and last_source in (None, "USER_EXPLICIT")


def is_agy_system_notice(last_type, last_source):
    return last_type == "SYSTEM_MESSAGE" and last_source in (None, "SYSTEM")


def inspect_transcript(path):
    tail_done = False
    tail_sys = False
    agy_turn = None
    tokens = None
    last_reply = None
    handed_over = False
    try:
        for raw in read_tail_lines(path):
            try:
                obj = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue
            if not isinstance(obj, dict):
                continue
            if not tail_done:
                t, src = obj.get("type"), obj.get("source")
                if is_agy_system_notice(t, src):
                    tail_sys = True
                else:
                    tail_done = True
                    if is_agy_user_turn(t, src):
                        agy_turn = "user"
                    elif tail_sys:
                        agy_turn = "job"
            tok = extract_tokens(obj)
            if tok is not None:
                if tokens is None:
                    tokens = tok
                    last_reply = parse_epoch(obj.get("timestamp") or obj.get("created_at"))
                if tok < SOFT_LIMIT:
                    break
            if wrote_handover(obj):
                handed_over = True
                if tokens is not None:
                    break
    except OSError:
        return 0, None, None, False
    if not tail_done and tail_sys:
        agy_turn = "job"
    return tokens or 0, agy_turn, last_reply, handed_over


def idle_block(marker_key, tokens, last_reply, now, state_dir, is_agy, is_job_notice):
    """Block message once the cache expired on a big session: a user's re-send passes, a job notice never does."""
    if tokens < IDLE_TOKENS or last_reply is None or now - last_reply < IDLE_SECONDS:
        return None
    idle_hours, k = (now - last_reply) / 3600, tokens // 1000
    cost = "" if is_agy else " (about $%.1f at API prices)" % (tokens * CACHE_WRITE_USD_PER_M / 1e6)
    if is_job_notice:
        return (
            "Idle %.1f h at %dK tokens: a background job ended, but waking this session would re-send the whole "
            "context%s. Start a fresh session from the notes in actions/ instead, or send a message to resume here."
            % (idle_hours, k, cost)
        )
    # Key on conversationId when present (survives AGY chunk rollover), else full path
    marker = os.path.join(state_dir, hashlib.sha1(marker_key.encode("utf-8")).hexdigest() + ".idle")
    stamp = repr(last_reply)
    try:
        with open(marker, encoding="utf-8") as f:
            if f.read() == stamp:
                return None
    except OSError:
        pass
    try:
        os.makedirs(state_dir, exist_ok=True)
        with open(marker, "w", encoding="utf-8") as f:
            f.write(stamp)
    except OSError:
        return None  # without the marker a re-send could never pass
    return (
        "Idle %.1f h at %dK tokens: the prompt cache has likely expired, so this message would re-send the whole "
        "context%s. Start a fresh session instead (from its handover file, if there is one), or send the message "
        "again to resume here." % (idle_hours, k, cost)
    )


def evaluate(payload, now=None, state_dir=IDLE_STATE_DIR):
    is_agy = "hookEventName" in payload
    event = payload.get("hookEventName") or payload.get("hook_event_name") or ""
    path = payload.get("transcriptPath") or payload.get("transcript_path") or ""
    if not isinstance(path, str) or not path or not os.path.isfile(path):
        return {}
    if event == "Stop":
        if payload.get("stop_hook_active") or payload.get("continuationActive"):
            return {}
        if is_agy and payload.get("terminationReason") != "NO_TOOL_CALL":
            return {}
    elif event == "PreInvocation":
        inv = to_int(payload.get("invocationNum"))
        if is_agy and inv is not None and inv != 0:
            return {}
    elif event != "UserPromptSubmit":
        return {}
    tokens, agy_turn, last_reply, handed_over = inspect_transcript(path)
    agy_user_turn = (agy_turn == "user") if is_agy else True
    is_job_notice = (
        agy_turn == "job"
        if is_agy
        else str(payload.get("prompt") or "").startswith(JOB_NOTICE_PREFIX)
    )
    conv_id = payload.get("conversationId")
    marker_key = conv_id if isinstance(conv_id, str) and conv_id else path
    if event != "Stop" and (agy_user_turn or is_job_notice):
        now = time.time() if now is None else now
        msg = idle_block(marker_key, tokens, last_reply, now, state_dir, is_agy, is_job_notice)
        if msg and is_agy:
            return {"injectSteps": [{"errorMessage": {"userMessage": msg}}], "terminationBehavior": "terminate"}
        if msg:
            return {"decision": "block", "reason": msg}
    if handed_over or tokens < SOFT_LIMIT:
        return {}
    k = tokens // 1000
    if event == "Stop":
        if tokens < HARD_LIMIT:
            return {}
        msg = "Context is at %dK tokens (limit %dK). Write handover to <ws>/src/md_files/handover/<session>.md and stop." % (
            k,
            HARD_LIMIT // 1000,
        )
        return {"decision": "continue" if is_agy else "block", "reason": msg}
    if is_agy and not agy_user_turn:
        return {}
    if tokens >= HARD_LIMIT:
        msg = "Context is at %dK tokens (past %dK limit). Write handover to <ws>/src/md_files/handover/<session>.md and stop." % (
            k,
            HARD_LIMIT // 1000,
        )
    else:
        msg = "Context is at %dK tokens (past %dK). Hand over to <ws>/src/md_files/handover/<session>.md at the next natural break." % (
            k,
            SOFT_LIMIT // 1000,
        )
    if is_agy:
        return {"injectSteps": [{"systemMessage": {"systemMessage": msg}}]}
    return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": msg}}


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = {}
    out = evaluate(payload) if isinstance(payload, dict) else {}
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    main()
