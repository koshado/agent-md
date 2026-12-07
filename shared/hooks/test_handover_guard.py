import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import handover_guard as hg


def write_jsonl(records):
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")
    return path


def claude_usage(inp, cache_read, cache_create=0, sidechain=False, tool_path=None):
    content = [{"type": "text", "text": "ok"}]
    if tool_path:
        content.append({"type": "tool_use", "name": "Write", "input": {"file_path": tool_path}})
    return {
        "type": "assistant",
        "isSidechain": sidechain,
        "message": {
            "content": content,
            "usage": {
                "input_tokens": inp,
                "cache_read_input_tokens": cache_read,
                "cache_creation_input_tokens": cache_create,
            },
        },
    }


def agy_planner(inp, cache_read, tool_path=None):
    rec = {"type": "PLANNER_RESPONSE", "input_tokens": inp, "cache_read_tokens": cache_read}
    if tool_path:
        rec["tool_calls"] = [{"name": "write_file", "args": {"Path": json.dumps(tool_path)}}]
    return rec


class HandoverGuardTests(unittest.TestCase):
    def setUp(self):
        self.paths = []

    def tearDown(self):
        for p in self.paths:
            if os.path.exists(p):
                os.unlink(p)

    def make_log(self, records):
        p = write_jsonl(records)
        self.paths.append(p)
        return p

    def test_claude_below_soft_is_silent(self):
        p = self.make_log([claude_usage(1000, 398000)])
        self.assertEqual(hg.evaluate({"hook_event_name": "UserPromptSubmit", "transcript_path": p}), {})
        self.assertEqual(hg.evaluate({"hook_event_name": "Stop", "transcript_path": p, "stop_hook_active": False}), {})

    def test_claude_soft_reminds_and_stop_allows(self):
        p = self.make_log([claude_usage(2000, 450000, 500)])
        out = hg.evaluate({"hook_event_name": "UserPromptSubmit", "transcript_path": p})
        self.assertIn("452K", out["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        self.assertEqual(hg.evaluate({"hook_event_name": "Stop", "transcript_path": p, "stop_hook_active": False}), {})

    def test_claude_hard_blocks_stop_unless_active_or_handed_over(self):
        p = self.make_log([claude_usage(1000, 605000)])
        out = hg.evaluate({"hook_event_name": "Stop", "transcript_path": p, "stop_hook_active": False})
        self.assertEqual(out["decision"], "block")
        self.assertIn("606K", out["reason"])
        self.assertEqual(hg.evaluate({"hook_event_name": "Stop", "transcript_path": p, "stop_hook_active": True}), {})

        p2 = self.make_log([
            claude_usage(1000, 605000, tool_path="/mnt/hdd/zmq_ws/src/md_files/handover/vision.md"),
            claude_usage(500, 607000),
        ])
        self.assertEqual(hg.evaluate({"hook_event_name": "Stop", "transcript_path": p2, "stop_hook_active": False}), {})

    def test_claude_ignores_sidechain_and_early_handover_write(self):
        p = self.make_log([
            claude_usage(1000, 90000, tool_path="/mnt/hdd/zmq_ws/src/md_files/handover/vision.md"),
            claude_usage(1000, 610000),
            claude_usage(100, 50000, sidechain=True),
        ])
        out = hg.evaluate({"hook_event_name": "Stop", "transcript_path": p, "stop_hook_active": False})
        self.assertEqual(out["decision"], "block")
        self.assertIn("611K", out["reason"])

    def test_agy_preinvocation_fires_only_on_user_input(self):
        p_tool = self.make_log([agy_planner(5000, 420000), {"type": "GENERIC"}])
        self.assertEqual(hg.evaluate({"hookEventName": "PreInvocation", "transcriptPath": p_tool}), {})

        p_user = self.make_log([agy_planner(5000, 420000), {"type": "USER_INPUT"}])
        out = hg.evaluate({"hookEventName": "PreInvocation", "transcriptPath": p_user})
        self.assertIn("425K", out["injectSteps"][0]["systemMessage"]["systemMessage"])

    def test_agy_stop_guards_continuation_cancel_and_handover(self):
        p = self.make_log([agy_planner(5000, 610000)])
        out = hg.evaluate({
            "hookEventName": "Stop",
            "transcriptPath": p,
            "continuationActive": False,
            "terminationReason": "NO_TOOL_CALL",
        })
        self.assertEqual(out["decision"], "continue")
        self.assertIn("615K", out["reason"])

        self.assertEqual(hg.evaluate({
            "hookEventName": "Stop",
            "transcriptPath": p,
            "continuationActive": True,
            "terminationReason": "NO_TOOL_CALL",
        }), {})
        self.assertEqual(hg.evaluate({
            "hookEventName": "Stop",
            "transcriptPath": p,
            "continuationActive": False,
            "terminationReason": "USER_CANCELED",
        }), {})

        p2 = self.make_log([
            agy_planner(2000, 608000, tool_path="/mnt/hdd/zmq_ws/src/md_files/handover/lead.md"),
            {"type": "GENERIC"},
            agy_planner(1000, 611000),
        ])
        self.assertEqual(hg.evaluate({
            "hookEventName": "Stop",
            "transcriptPath": p2,
            "continuationActive": False,
            "terminationReason": "NO_TOOL_CALL",
        }), {})

    def test_cli_roundtrip_and_invalid_input(self):
        script = os.path.join(os.path.dirname(__file__), "handover_guard.py")
        p = self.make_log([claude_usage(1000, 605000)])
        proc = subprocess.run(
            [sys.executable, script],
            input=json.dumps({"hook_event_name": "Stop", "transcript_path": p, "stop_hook_active": False}),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            check=True,
        )
        self.assertEqual(json.loads(proc.stdout)["decision"], "block")

        bad = subprocess.run(
            [sys.executable, script],
            input="not-json",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            check=True,
        )
        self.assertEqual(bad.stdout, "")

    def test_chunk_boundary_tail_scan(self):
        filler = [{"type": "GENERIC", "content": "x" * 10000} for _ in range(40)]
        p = self.make_log([agy_planner(5000, 610000)] + filler)
        out = hg.evaluate({
            "hookEventName": "Stop",
            "transcriptPath": p,
            "continuationActive": False,
            "terminationReason": "NO_TOOL_CALL",
        })
        self.assertEqual(out["decision"], "continue")


if __name__ == "__main__":
    unittest.main()
