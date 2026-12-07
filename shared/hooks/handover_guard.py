#!/usr/bin/env python3
import json
import os
import sys

SOFT_LIMIT = 400000
HARD_LIMIT = 600000
CHUNK_SIZE = 262144
HANDOVER_MARKER = "md_files/handover/"
WRITE_TOOLS = frozenset(("Write", "Edit", "write_file", "edit_file"))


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


def extract_tokens(obj):
    t = obj.get("type")
    if t == "PLANNER_RESPONSE":
        inp = obj.get("input_tokens")
        if isinstance(inp, int):
            return inp + int(obj.get("cache_read_tokens") or 0)
    if t == "assistant" and not obj.get("isSidechain"):
        usage = (obj.get("message") or {}).get("usage")
        if isinstance(usage, dict):
            return (
                int(usage.get("input_tokens") or 0)
                + int(usage.get("cache_read_input_tokens") or 0)
                + int(usage.get("cache_creation_input_tokens") or 0)
            )
    return None


def wrote_handover(obj):
    t = obj.get("type")
    if t == "PLANNER_RESPONSE":
        for tc in obj.get("tool_calls") or ():
            if tc.get("name") in WRITE_TOOLS and HANDOVER_MARKER in str(tc.get("args") or ""):
                return True
    if t == "assistant" and not obj.get("isSidechain"):
        content = (obj.get("message") or {}).get("content")
        if isinstance(content, list):
            for block in content:
                if (
                    isinstance(block, dict)
                    and block.get("type") == "tool_use"
                    and block.get("name") in WRITE_TOOLS
                    and HANDOVER_MARKER in str(block.get("input") or "")
                ):
                    return True
    return False


def inspect_transcript(path):
    last_type = None
    tokens = None
    handed_over = False
    for raw in read_tail_lines(path):
        try:
            obj = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        if last_type is None:
            last_type = obj.get("type")
        tok = extract_tokens(obj)
        if tok is not None:
            if tokens is None:
                tokens = tok
            if tok < SOFT_LIMIT:
                break
        if wrote_handover(obj):
            handed_over = True
            if tokens is not None:
                break
    return tokens or 0, last_type, handed_over


def evaluate(payload):
    is_agy = "hookEventName" in payload
    event = payload.get("hookEventName") or payload.get("hook_event_name") or ""
    path = payload.get("transcriptPath") or payload.get("transcript_path") or ""
    if not path or not os.path.isfile(path):
        return {}
    if event == "Stop":
        if payload.get("stop_hook_active") or payload.get("continuationActive"):
            return {}
        reason = payload.get("terminationReason")
        if is_agy and reason and reason != "NO_TOOL_CALL":
            return {}
    elif event not in ("UserPromptSubmit", "PreInvocation"):
        return {}
    tokens, last_type, handed_over = inspect_transcript(path)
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
    if is_agy and last_type != "USER_INPUT":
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
    if out:
        sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    main()
