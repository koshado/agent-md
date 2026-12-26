import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))
import handover_guard as hg


def write_jsonl(records):
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        for r in records:
            f.write((r if isinstance(r, str) else json.dumps(r)) + "\n")
    return path


def claude_usage(inp, cache_read, cache_create=0, sidechain=False, tool_name="Write", tool_path=None, extra_content=None):
    content = [{"type": "text", "text": "ok"}]
    if tool_path:
        tool_input = {"file_path": tool_path}
        if extra_content is not None:
            tool_input["content"] = extra_content
        content.append({"type": "tool_use", "name": tool_name, "input": tool_input})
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


def agy_planner(inp, cache_read, tool_name="write_file", tool_path=None, extra_content=None):
    rec = {"type": "PLANNER_RESPONSE", "input_tokens": inp, "cache_read_tokens": cache_read}
    if tool_path:
        args = {"Path": json.dumps(tool_path)}
        if extra_content is not None:
            args["Content"] = extra_content
        rec["tool_calls"] = [{"name": tool_name, "args": args}]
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

    def test_claude_soft_reminds_with_cache_creation_and_stop_allows(self):
        p = self.make_log([claude_usage(1000, 450000, 1500)])
        out = hg.evaluate({"hook_event_name": "UserPromptSubmit", "transcript_path": p})
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("452K", ctx)
        self.assertIn("natural break", ctx)
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        self.assertEqual(hg.evaluate({"hook_event_name": "Stop", "transcript_path": p, "stop_hook_active": False}), {})

    def test_hard_limit_message_on_prompt_events(self):
        p_claude = self.make_log([claude_usage(1000, 610000)])
        out_c = hg.evaluate({"hook_event_name": "UserPromptSubmit", "transcript_path": p_claude})
        self.assertIn("past 600K limit", out_c["hookSpecificOutput"]["additionalContext"])

        p_agy = self.make_log([agy_planner(5000, 610000), {"type": "USER_INPUT"}])
        out_a = hg.evaluate({"hookEventName": "PreInvocation", "transcriptPath": p_agy})
        self.assertIn("past 600K limit", out_a["injectSteps"][0]["systemMessage"]["systemMessage"])

    def test_claude_hard_blocks_stop_unless_active_or_handed_over(self):
        p = self.make_log([claude_usage(1000, 605000)])
        out = hg.evaluate({"hook_event_name": "Stop", "transcript_path": p, "stop_hook_active": False})
        self.assertEqual(out["decision"], "block")
        self.assertIn("606K", out["reason"])
        self.assertEqual(hg.evaluate({"hook_event_name": "Stop", "transcript_path": p, "stop_hook_active": True}), {})

        for tool_name in ("Write", "Edit"):
            p2 = self.make_log([
                claude_usage(1000, 605000, tool_name=tool_name, tool_path="/mnt/hdd/zmq_ws/src/md_files/handover/vision.md"),
                claude_usage(500, 607000),
            ])
            self.assertEqual(hg.evaluate({"hook_event_name": "Stop", "transcript_path": p2, "stop_hook_active": False}), {})

    def test_non_handover_writes_and_sidechain_do_not_silence_guard(self):
        p_claude = self.make_log([
            claude_usage(1000, 90000, tool_path="/mnt/hdd/zmq_ws/src/md_files/handover/vision.md"),
            claude_usage(
                1000,
                610000,
                tool_name="Edit",
                tool_path="/mnt/hdd/agent-md/CLAUDE.md",
                extra_content="write to md_files/handover/<session>.md",
            ),
            claude_usage(
                100,
                50000,
                sidechain=True,
                tool_path="/mnt/hdd/zmq_ws/src/md_files/handover/sub.md",
            ),
        ])
        out_c = hg.evaluate({"hook_event_name": "Stop", "transcript_path": p_claude, "stop_hook_active": False})
        self.assertEqual(out_c["decision"], "block")
        self.assertIn("611K", out_c["reason"])

        p_agy = self.make_log([
            agy_planner(
                5000,
                610000,
                tool_name="edit_file",
                tool_path="/mnt/hdd/agent-md/CLAUDE.md",
                extra_content="mentions md_files/handover/ in body",
            ),
        ])
        out_a = hg.evaluate({
            "hookEventName": "Stop",
            "transcriptPath": p_agy,
            "continuationActive": False,
            "terminationReason": "NO_TOOL_CALL",
        })
        self.assertEqual(out_a["decision"], "continue")

    def test_shell_writes_silence_guard_and_shell_reads_do_not(self):
        handover = "/mnt/hdd/zmq_ws/src/md_files/handover/vision.md"
        stop = {"hook_event_name": "Stop", "stop_hook_active": False}
        agy_stop = {"hookEventName": "Stop", "continuationActive": False, "terminationReason": "NO_TOOL_CALL"}

        def claude_shell(cmd):
            rec = claude_usage(1000, 605000)
            rec["message"]["content"].append({"type": "tool_use", "name": "Bash", "input": {"command": cmd}})
            return rec

        def agy_shell(cmd):
            rec = agy_planner(5000, 605000)
            rec["tool_calls"] = [{"name": "run_command", "args": {"CommandLine": cmd}}]
            return rec

        writes = (
            "cat > %s <<'EOF'" % handover,
            "cat <<'EOF' > \"%s\"" % handover,
            "printf x | tee -a %s" % handover,
        )
        for cmd in writes:
            p = self.make_log([claude_shell(cmd), claude_usage(500, 607000)])
            self.assertEqual(hg.evaluate(dict(stop, transcript_path=p)), {}, cmd)
            p = self.make_log([agy_shell(cmd), agy_planner(1000, 607000)])
            self.assertEqual(hg.evaluate(dict(agy_stop, transcriptPath=p)), {}, cmd)

        reads = ("cat %s" % handover, "ls /mnt/hdd/zmq_ws/src/md_files/handover/ 2>/dev/null")
        for cmd in reads:
            p = self.make_log([claude_shell(cmd), claude_usage(500, 607000)])
            self.assertEqual(hg.evaluate(dict(stop, transcript_path=p))["decision"], "block", cmd)
            p = self.make_log([agy_shell(cmd), agy_planner(1000, 607000)])
            self.assertEqual(hg.evaluate(dict(agy_stop, transcriptPath=p))["decision"], "continue", cmd)

    def test_agy_preinvocation_fires_only_on_user_input(self):
        p_tool = self.make_log([agy_planner(5000, 420000), {"type": "GENERIC"}])
        self.assertEqual(hg.evaluate({"hookEventName": "PreInvocation", "transcriptPath": p_tool}), {})

        p_user = self.make_log([agy_planner(5000, 420000), {"type": "USER_INPUT"}])
        out = hg.evaluate({"hookEventName": "PreInvocation", "transcriptPath": p_user})
        self.assertIn("425K", out["injectSteps"][0]["systemMessage"]["systemMessage"])

    def test_agy_stop_guards_continuation_reason_and_handover(self):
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
        self.assertEqual(hg.evaluate({
            "hookEventName": "Stop",
            "transcriptPath": p,
            "continuationActive": False,
        }), {})

        for tool_name in ("write_file", "edit_file"):
            p2 = self.make_log([
                agy_planner(2000, 608000, tool_name=tool_name, tool_path="/mnt/hdd/zmq_ws/src/md_files/handover/lead.md"),
                {"type": "GENERIC"},
                agy_planner(1000, 611000),
            ])
            self.assertEqual(hg.evaluate({
                "hookEventName": "Stop",
                "transcriptPath": p2,
                "continuationActive": False,
                "terminationReason": "NO_TOOL_CALL",
            }), {})

    def test_idle_big_session_blocks_first_prompt_and_resend_passes(self):
        def stamped(tokens, stamp):
            rec = claude_usage(1000, tokens)
            rec["timestamp"] = stamp
            return rec

        reply = hg.parse_epoch("2026-12-09T06:00:00.000Z")
        state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, state, ignore_errors=True)
        prompt = {"hook_event_name": "UserPromptSubmit"}
        p = self.make_log([stamped(299000, "2026-12-09T06:00:00.000Z")])

        out = hg.evaluate(dict(prompt, transcript_path=p), now=reply + 2 * 3600, state_dir=state)
        self.assertEqual(out["decision"], "block")
        self.assertIn("Idle 2.0 h at 300K", out["reason"])
        self.assertIn("$2.4", out["reason"])
        self.assertEqual(hg.evaluate(dict(prompt, transcript_path=p), now=reply + 2 * 3600 + 30, state_dir=state), {})

        p_next = self.make_log([stamped(299000, "2026-12-09T06:00:00.000Z"), stamped(305000, "2026-12-09T08:01:00.000Z")])
        later = hg.parse_epoch("2026-12-09T09:30:00.000Z")
        self.assertEqual(hg.evaluate(dict(prompt, transcript_path=p_next), now=later, state_dir=state)["decision"], "block")

        quiet = (
            (self.make_log([stamped(140000, "2026-12-09T06:00:00.000Z")]), "UserPromptSubmit", reply + 2 * 3600),
            (self.make_log([stamped(299000, "2026-12-09T06:00:00.000Z")]), "UserPromptSubmit", reply + 50 * 60),
            (self.make_log([stamped(299000, "not-a-time")]), "UserPromptSubmit", reply + 2 * 3600),
            (self.make_log([claude_usage(1000, 299000)]), "UserPromptSubmit", reply + 2 * 3600),
            (self.make_log([stamped(299000, "2026-12-09T06:00:00.000Z")]), "Stop", reply + 2 * 3600),
        )
        for path, event, now in quiet:
            self.assertEqual(hg.evaluate({"hook_event_name": event, "transcript_path": path}, now=now, state_dir=state), {})

        blocker = os.path.join(state, "not-a-dir")
        open(blocker, "w").close()
        p_fresh = self.make_log([stamped(299000, "2026-12-09T06:00:00.000Z")])
        self.assertEqual(hg.evaluate(dict(prompt, transcript_path=p_fresh), now=reply + 2 * 3600, state_dir=blocker), {})

    def test_idle_big_session_blocks_every_job_notice_and_still_warns_the_user(self):
        rec = claude_usage(1000, 299000)
        rec["timestamp"] = "2026-12-09T06:00:00.000Z"
        reply = hg.parse_epoch(rec["timestamp"])
        p = self.make_log([rec])
        state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, state, ignore_errors=True)
        notice = "<task-notification>\n<task-id>b1</task-id>\n<status>completed</status>\n</task-notification>"

        def submit(prompt, hours, path=p, state_dir=state):
            payload = {"hook_event_name": "UserPromptSubmit", "transcript_path": path, "prompt": prompt}
            return hg.evaluate(payload, now=reply + hours * 3600, state_dir=state_dir)

        for _ in range(2):
            out = submit(notice, 2)
            self.assertEqual(out["decision"], "block")
            self.assertIn("background job", out["reason"])
            self.assertIn("300K", out["reason"])
        self.assertEqual(os.listdir(state), [])

        self.assertIn("send the message again", submit("continue", 2)["reason"])
        self.assertEqual(submit(notice, 2)["decision"], "block")
        self.assertEqual(submit("continue", 2), {})

        not_a_dir = os.path.join(state, "not-a-dir")
        open(not_a_dir, "w").close()
        self.assertEqual(submit(notice, 2, state_dir=not_a_dir)["decision"], "block")

        small = claude_usage(1000, 140000)
        small["timestamp"] = rec["timestamp"]
        self.assertEqual(submit(notice, 0.8), {})
        self.assertEqual(submit(notice, 2, path=self.make_log([small])), {})
        self.assertEqual(submit(None, 0.8), {})

    def test_idle_uses_the_real_clock_when_no_time_is_given(self):
        state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, state, ignore_errors=True)

        def submit(age_seconds):
            rec = claude_usage(1000, 299000)
            rec["timestamp"] = datetime.fromtimestamp(time.time() - age_seconds, timezone.utc).isoformat()
            payload = {"hook_event_name": "UserPromptSubmit", "transcript_path": self.make_log([rec])}
            return hg.evaluate(payload, state_dir=state)

        self.assertIn("Idle 2.0 h at 300K", submit(2 * 3600).get("reason", ""))
        self.assertEqual(submit(60), {})

    def test_idle_block_creates_a_missing_state_folder(self):
        parent = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, parent, ignore_errors=True)
        state = os.path.join(parent, "handover_guard")
        rec = claude_usage(1000, 299000)
        rec["timestamp"] = "2026-12-09T06:00:00.000Z"
        payload = {"hook_event_name": "UserPromptSubmit", "transcript_path": self.make_log([rec])}
        now = hg.parse_epoch(rec["timestamp"]) + 2 * 3600
        self.assertEqual(hg.evaluate(payload, now=now, state_dir=state).get("decision"), "block")
        self.assertEqual(hg.evaluate(payload, now=now, state_dir=state), {})

    def test_agy_idle_terminates_first_prompt_and_resend_passes(self):
        reply = agy_planner(5000, 295000)
        reply["created_at"] = "2026-12-09T06:00:00Z"
        now = hg.parse_epoch("2026-12-09T08:00:00Z")
        state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, state, ignore_errors=True)
        dirs = [tempfile.mkdtemp(), tempfile.mkdtemp()]
        paths = []
        for d in dirs:
            self.addCleanup(shutil.rmtree, d, ignore_errors=True)
            path = os.path.join(d, "00000004.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                f.write(json.dumps(reply) + "\n" + json.dumps({"type": "USER_INPUT"}) + "\n")
            paths.append(path)

        def prompt(path):
            return hg.evaluate({"hookEventName": "PreInvocation", "transcriptPath": path}, now=now, state_dir=state)

        out = prompt(paths[0])
        self.assertEqual(out["terminationBehavior"], "terminate")
        msg = out["injectSteps"][0]["errorMessage"]["userMessage"]
        self.assertIn("Idle 2.0 h at 300K", msg)
        self.assertNotIn("$", msg)
        self.assertEqual(prompt(paths[0]), {})
        self.assertEqual(prompt(paths[1])["terminationBehavior"], "terminate")

        tool_step = self.make_log([reply, {"type": "GENERIC"}])
        self.assertEqual(hg.evaluate({"hookEventName": "PreInvocation", "transcriptPath": tool_step}, now=now, state_dir=state), {})

    def test_agy_idle_blocks_every_job_notice_and_still_warns_the_user(self):
        reply = agy_planner(5000, 295000)
        reply["created_at"] = "2026-12-09T06:00:00Z"
        reply_t = hg.parse_epoch(reply["created_at"])
        state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, state, ignore_errors=True)
        task_msg = {
            "type": "SYSTEM_MESSAGE",
            "source": "SYSTEM",
            "content": '<SYSTEM_MESSAGE>\n[Message] sender=conv-job/task-6 content=Task id "conv-job/task-6" finished',
        }
        err_msg = {"type": "ERROR_MESSAGE", "source": "SYSTEM_SDK", "content": ""}
        user_msg = {"type": "USER_INPUT", "source": "USER_EXPLICIT"}

        def invoke(records, hours, inv=0, state_dir=state):
            payload = {
                "hookEventName": "PreInvocation",
                "conversationId": "conv-job",
                "transcriptPath": self.make_log(records),
                "invocationNum": inv,
            }
            return hg.evaluate(payload, now=reply_t + hours * 3600, state_dir=state_dir)

        for records in ([reply, task_msg], [reply, task_msg, err_msg, task_msg], [reply, task_msg, task_msg]):
            out = invoke(records, 2)
            self.assertEqual(out["terminationBehavior"], "terminate")
            msg = out["injectSteps"][0]["errorMessage"]["userMessage"]
            self.assertIn("background job", msg)
            self.assertIn("300K", msg)
            self.assertNotIn("$", msg)
        self.assertEqual(os.listdir(state), [])

        first_user = invoke([reply, task_msg, err_msg, user_msg], 2)
        self.assertEqual(first_user["terminationBehavior"], "terminate")
        self.assertIn("send the message again", first_user["injectSteps"][0]["errorMessage"]["userMessage"])
        self.assertEqual(invoke([reply, user_msg, err_msg, task_msg], 2)["terminationBehavior"], "terminate")
        self.assertEqual(invoke([reply, user_msg, err_msg, user_msg], 2), {})

        not_a_dir = os.path.join(state, "not-a-dir")
        open(not_a_dir, "w").close()
        self.assertEqual(invoke([reply, task_msg], 2, state_dir=not_a_dir)["terminationBehavior"], "terminate")

        small = agy_planner(5000, 135000)
        small["created_at"] = reply["created_at"]
        big = agy_planner(5000, 445000)
        big["created_at"] = reply["created_at"]
        sdk_msg = {"type": "SYSTEM_MESSAGE", "source": "SYSTEM_SDK", "content": "injected"}
        self.assertEqual(invoke([reply, task_msg], 0.8), {})
        self.assertEqual(invoke([big, task_msg], 0.8), {})
        self.assertEqual(invoke([small, task_msg], 2), {})
        self.assertEqual(invoke([reply, task_msg], 2, inv=1), {})
        self.assertEqual(invoke([reply, sdk_msg], 2), {})
        self.assertEqual(invoke([task_msg], 2), {})

    def test_agy_user_prompt_with_trailing_system_notice_is_user_turn(self):
        reply = agy_planner(5000, 445000)
        reply["created_at"] = "2026-12-09T06:00:00Z"
        reply_t = hg.parse_epoch(reply["created_at"])
        state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, state, ignore_errors=True)
        user_msg = {"type": "USER_INPUT", "source": "USER_EXPLICIT"}
        restart_notice = {
            "type": "SYSTEM_MESSAGE",
            "source": "SYSTEM",
            "content": "[Notice] All your subagents and background tasks have been stopped due to server restart.",
        }
        p = self.make_log([reply, user_msg, restart_notice])
        payload = {"hookEventName": "PreInvocation", "conversationId": "conv-restart", "transcriptPath": p, "invocationNum": 0}

        first = hg.evaluate(payload, now=reply_t + 2 * 3600, state_dir=state)
        self.assertEqual(first["terminationBehavior"], "terminate")
        self.assertIn("send the message again", first["injectSteps"][0]["errorMessage"]["userMessage"])

        resend = hg.evaluate(payload, now=reply_t + 2 * 3600 + 20, state_dir=state)
        self.assertNotIn("terminationBehavior", resend)
        self.assertIn("450K", resend["injectSteps"][0]["systemMessage"]["systemMessage"])

    def test_zero_token_stand_in_reply_does_not_hide_session_size(self):
        stand_in = claude_usage(0, 0)
        stand_in["message"]["model"] = "<synthetic>"
        p = self.make_log([claude_usage(1000, 605000), stand_in])
        out = hg.evaluate({"hook_event_name": "Stop", "transcript_path": p, "stop_hook_active": False})
        self.assertEqual(out["decision"], "block")
        self.assertIn("606K", out["reason"])

        real = claude_usage(1000, 299000)
        real["timestamp"] = "2026-12-09T06:00:00.000Z"
        stand_in["timestamp"] = "2026-12-09T07:59:00.000Z"
        p_idle = self.make_log([real, stand_in])
        state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, state, ignore_errors=True)
        now = hg.parse_epoch("2026-12-09T08:00:00.000Z")
        out = hg.evaluate({"hook_event_name": "UserPromptSubmit", "transcript_path": p_idle}, now=now, state_dir=state)
        self.assertIn("Idle 2.0 h at 300K", out["reason"])

        p_agy = self.make_log([agy_planner(5000, 610000), agy_planner(0, 0)])
        out = hg.evaluate({
            "hookEventName": "Stop",
            "transcriptPath": p_agy,
            "continuationActive": False,
            "terminationReason": "NO_TOOL_CALL",
        })
        self.assertEqual(out["decision"], "continue")
        self.assertIn("615K", out["reason"])

    def test_fail_open_on_missing_corrupt_and_unknown_inputs(self):
        self.assertEqual(hg.evaluate({"hook_event_name": "Stop"}), {})
        self.assertEqual(hg.evaluate({"hook_event_name": "Stop", "transcript_path": "/nonexistent/path.jsonl"}), {})
        self.assertEqual(hg.evaluate({"hook_event_name": "Stop", "transcript_path": ["bad"]}), {})
        self.assertEqual(hg.evaluate({"hook_event_name": "Stop", "transcript_path": 0}), {})

        p = self.make_log([
            "{broken-json",
            ["not-a-dict"],
            {"type": "assistant", "message": "not-a-dict"},
            {"type": "PLANNER_RESPONSE", "input_tokens": "bad", "tool_calls": "bad"},
            claude_usage(1000, 610000),
        ])
        self.assertEqual(hg.evaluate({"hook_event_name": "PreToolUse", "transcript_path": p}), {})
        out = hg.evaluate({"hook_event_name": "Stop", "transcript_path": p, "stop_hook_active": False})
        self.assertEqual(out["decision"], "block")

    def test_cli_roundtrip_emits_json_even_on_noop(self):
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

        for raw_in in ("not-json", "[]", json.dumps({"hookEventName": "Stop", "transcriptPath": p, "continuationActive": True})):
            res = subprocess.run(
                [sys.executable, script],
                input=raw_in,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                check=True,
            )
            self.assertEqual(json.loads(res.stdout), {})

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

    def test_agy_idle_marker_survives_chunk_rollover_with_conversation_id(self):
        reply = agy_planner(5000, 295000)
        reply["created_at"] = "2026-12-09T06:00:00Z"
        now = hg.parse_epoch("2026-12-09T08:00:00Z")
        state = tempfile.mkdtemp()
        work = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, state, ignore_errors=True)
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)

        chunk_a = os.path.join(work, "00000004.jsonl")
        chunk_b = os.path.join(work, "00000005.jsonl")
        content = json.dumps(reply) + "\n" + json.dumps({"type": "USER_INPUT", "source": "USER_EXPLICIT"}) + "\n"
        for p in (chunk_a, chunk_b):
            with open(p, "w", encoding="utf-8") as f:
                f.write(content)

        first = hg.evaluate(
            {"hookEventName": "PreInvocation", "conversationId": "conv-1", "transcriptPath": chunk_a, "invocationNum": 0},
            now=now,
            state_dir=state,
        )
        self.assertEqual(first["terminationBehavior"], "terminate")
        resend = hg.evaluate(
            {"hookEventName": "PreInvocation", "conversationId": "conv-1", "transcriptPath": chunk_b, "invocationNum": 0},
            now=now + 30,
            state_dir=state,
        )
        self.assertEqual(resend, {})
        other = hg.evaluate(
            {"hookEventName": "PreInvocation", "conversationId": "conv-2", "transcriptPath": chunk_a, "invocationNum": 0},
            now=now,
            state_dir=state,
        )
        self.assertEqual(other["terminationBehavior"], "terminate")
        for bad_id in ("", 123):
            p_fb_a = self.make_log([reply, {"type": "USER_INPUT", "source": "USER_EXPLICIT"}])
            p_fb_b = self.make_log([reply, {"type": "USER_INPUT", "source": "USER_EXPLICIT"}])
            fb_first = hg.evaluate(
                {"hookEventName": "PreInvocation", "conversationId": bad_id, "transcriptPath": p_fb_a, "invocationNum": 0},
                now=now,
                state_dir=state,
            )
            self.assertEqual(fb_first["terminationBehavior"], "terminate")
            fb_resend = hg.evaluate(
                {"hookEventName": "PreInvocation", "transcriptPath": p_fb_a, "invocationNum": 0},
                now=now + 30,
                state_dir=state,
            )
            self.assertEqual(fb_resend, {})
            fb_other = hg.evaluate(
                {"hookEventName": "PreInvocation", "conversationId": bad_id, "transcriptPath": p_fb_b, "invocationNum": 0},
                now=now,
                state_dir=state,
            )
            self.assertEqual(fb_other["terminationBehavior"], "terminate")

    def test_agy_preinvocation_gates_on_invocation_num_and_user_source(self):
        reply = agy_planner(5000, 445000)
        reply["created_at"] = "2026-12-09T06:00:00Z"
        now = hg.parse_epoch("2026-12-09T08:00:00Z")
        state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, state, ignore_errors=True)

        p_user = self.make_log([reply, {"type": "USER_INPUT", "source": "USER_EXPLICIT"}])
        p_agent = self.make_log([reply, {"type": "USER_INPUT", "source": "AGENT"}])

        self.assertEqual(
            hg.evaluate({"hookEventName": "PreInvocation", "transcriptPath": p_user, "invocationNum": 1}, now=now, state_dir=state),
            {},
        )
        self.assertEqual(
            hg.evaluate({"hookEventName": "PreInvocation", "transcriptPath": p_agent, "invocationNum": 0}, now=now, state_dir=state),
            {},
        )
        p_untyped_tail = self.make_log([reply, {"type": "USER_INPUT", "source": "USER_EXPLICIT"}, {"note": "no-type"}])
        self.assertEqual(
            hg.evaluate({"hookEventName": "PreInvocation", "transcriptPath": p_untyped_tail, "invocationNum": 0}, now=now, state_dir=state),
            {},
        )
        for bad_inv in ("bad", True):
            p_bad_inv = self.make_log([reply, {"type": "USER_INPUT", "source": "USER_EXPLICIT"}])
            out_bad = hg.evaluate(
                {"hookEventName": "PreInvocation", "transcriptPath": p_bad_inv, "invocationNum": bad_inv},
                now=now,
                state_dir=state,
            )
            self.assertEqual(out_bad["terminationBehavior"], "terminate")
        out = hg.evaluate({"hookEventName": "PreInvocation", "transcriptPath": p_user, "invocationNum": 0}, now=now, state_dir=state)
        self.assertEqual(out["terminationBehavior"], "terminate")

    def test_agy_stop_silent_on_terminal_custom_hook(self):
        p = self.make_log([agy_planner(5000, 610000)])
        out = hg.evaluate({
            "hookEventName": "Stop",
            "transcriptPath": p,
            "continuationActive": False,
            "terminationReason": "TERMINAL_CUSTOM_HOOK",
        })
        self.assertEqual(out, {})

    def test_agy_idle_above_soft_limit_reminds_on_resend(self):
        reply = agy_planner(5000, 445000)
        reply["created_at"] = "2026-12-09T06:00:00Z"
        now = hg.parse_epoch("2026-12-09T08:00:00Z")
        state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, state, ignore_errors=True)
        p = self.make_log([reply, {"type": "USER_INPUT", "source": "USER_EXPLICIT"}])
        payload = {"hookEventName": "PreInvocation", "conversationId": "conv-soft", "transcriptPath": p, "invocationNum": 0}

        first = hg.evaluate(payload, now=now, state_dir=state)
        self.assertEqual(first["terminationBehavior"], "terminate")
        self.assertIn("Idle 2.0 h at 450K", first["injectSteps"][0]["errorMessage"]["userMessage"])
        self.assertNotIn("$", first["injectSteps"][0]["errorMessage"]["userMessage"])

        resend = hg.evaluate(payload, now=now + 20, state_dir=state)
        self.assertNotIn("terminationBehavior", resend)
        msg = resend["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("450K", msg)
        self.assertIn("natural break", msg)

    def test_agy_idle_quiet_cases_and_zero_token_reply(self):
        def stamped(inp, cache, stamp):
            rec = agy_planner(inp, cache)
            if stamp is not None:
                rec["created_at"] = stamp
            return rec

        reply_t = hg.parse_epoch("2026-12-09T06:00:00Z")
        state = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, state, ignore_errors=True)
        user_step = {"type": "USER_INPUT", "source": "USER_EXPLICIT"}

        quiet = (
            (self.make_log([stamped(5000, 135000, "2026-12-09T06:00:00Z"), user_step]), reply_t + 2 * 3600),
            (self.make_log([stamped(5000, 295000, "2026-12-09T06:00:00Z"), user_step]), reply_t + 50 * 60),
            (self.make_log([stamped(5000, 295000, "not-a-time"), user_step]), reply_t + 2 * 3600),
            (self.make_log([stamped(5000, 295000, None), user_step]), reply_t + 2 * 3600),
        )
        for path, now in quiet:
            self.assertEqual(
                hg.evaluate({"hookEventName": "PreInvocation", "transcriptPath": path, "invocationNum": 0}, now=now, state_dir=state),
                {},
            )

        p_zero = self.make_log([
            stamped(5000, 295000, "2026-12-09T06:00:00Z"),
            stamped(0, 0, "2026-12-09T07:59:00Z"),
            user_step,
        ])
        out = hg.evaluate(
            {"hookEventName": "PreInvocation", "transcriptPath": p_zero, "invocationNum": 0},
            now=reply_t + 2 * 3600,
            state_dir=state,
        )
        self.assertEqual(out["terminationBehavior"], "terminate")
        self.assertIn("Idle 2.0 h at 300K", out["injectSteps"][0]["errorMessage"]["userMessage"])

    def test_agy_planner_with_omitted_input_tokens_counts_cache_read(self):
        p = self.make_log([{"type": "PLANNER_RESPONSE", "cache_read_tokens": 610000}])
        out = hg.evaluate({
            "hookEventName": "Stop",
            "transcriptPath": p,
            "continuationActive": False,
            "terminationReason": "NO_TOOL_CALL",
        })
        self.assertEqual(out["decision"], "continue")
        self.assertIn("610K", out["reason"])

    def test_parse_epoch_handles_variable_fractional_seconds(self):
        base = hg.parse_epoch("2026-12-09T06:00:00Z")
        self.assertIsNotNone(base)
        self.assertAlmostEqual(hg.parse_epoch("2026-12-09T06:00:00z"), base, places=6)
        self.assertAlmostEqual(hg.parse_epoch("2026-12-09T06:00:00.5Z"), base + 0.5, places=6)
        self.assertAlmostEqual(hg.parse_epoch("2026-12-09T06:00:00.000Z"), base, places=6)
        self.assertAlmostEqual(hg.parse_epoch("2026-12-09T06:00:00.12345Z"), base + 0.12345, places=6)
        self.assertAlmostEqual(hg.parse_epoch("2026-12-09T06:00:00.123456789Z"), base + 0.123456, places=6)
        self.assertAlmostEqual(hg.parse_epoch("2026-12-09T14:00:00.5+08:00"), base + 0.5, places=6)
        self.assertAlmostEqual(hg.parse_epoch("2026-12-09T14:00:00.5+0800"), base + 0.5, places=6)
        self.assertAlmostEqual(hg.parse_epoch("2026-12-09T01:00:00-0500"), base, places=6)
        self.assertAlmostEqual(hg.parse_epoch("2026-12-09T14:00:00+08"), base, places=6)
        self.assertIsNone(hg.parse_epoch("2026-12-09T06:00:00.Z"))
        self.assertIsNone(hg.parse_epoch("2026-12-09T14:00:00+08:"))
        self.assertIsNone(hg.parse_epoch("2026-12-09T14:00:00+08:60"))
        self.assertIsNone(hg.parse_epoch("2026-12-09T14:00:00+25:00"))
        self.assertIsNone(hg.parse_epoch("2026-13-09T06:00:00Z"))
        self.assertIsNone(hg.parse_epoch("2026-12-09T06:00:00Z\n"))
        self.assertIsNone(hg.parse_epoch("not-a-time"))
        self.assertIsNone(hg.parse_epoch(None))


if __name__ == "__main__":
    unittest.main()
