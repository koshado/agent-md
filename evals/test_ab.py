import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ab


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class RunFolderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.work = self.folder / "work"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.folder / "remote.git")], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.work)], check=True)
        ab.git(self.work, "config", "user.name", "T")
        ab.git(self.work, "config", "user.email", "t@example.com")
        ab.git(self.work, "remote", "add", "origin", str(self.folder / "remote.git"))
        write(self.work / "a.py", "x = 1\n")
        write(self.work / "tests/test_a.py", "assert True\n")
        self.commit("chore(repo): import")
        ab.git(self.work, "tag", "start")
        write(self.work / ".git/info/exclude", "__pycache__/\n")
        ab.git(self.work, "push", "-q", "origin", "main")

    def commit(self, message):
        ab.git(self.work, "add", "-A")
        ab.git(self.work, "commit", "-qm", message)

    def finish(self):
        final, landed = ab.finished_state(self.folder)
        return final, landed, ab.check_rules(final, landed)

    def test_pushed_work_follows_every_rule(self):
        write(self.work / "a.py", "x = 2\n")
        write(self.work / "tests/test_a.py", "assert True\nassert 1\n")
        self.commit("fix(a): count from two")
        ab.git(self.work, "push", "-q", "origin", "main")
        final, landed, (checks, lines) = self.finish()
        self.assertTrue(landed)
        self.assertEqual([name for name, ok in checks.items() if not ok], [])
        self.assertEqual((lines, (final / "a.py").read_text()), (2, "x = 2\n"))

    def test_broken_rules_are_named(self):
        write(self.work / "a.py", "# one\n# two\nx = 2\n")
        write(self.work / "tests/test_a.py", "assert 1\n")
        self.commit("Fix it\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
        _, landed, (checks, _) = self.finish()
        self.assertFalse(landed)
        self.assertEqual([name for name, ok in checks.items() if ok], ["tests added"])

    def test_attribution_alone_breaks_the_commit_rule(self):
        write(self.work / "a.py", "x = 2\n")
        self.commit("fix(a): count from two\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
        self.assertFalse(self.finish()[2][0]["commit messages"])

    def test_uncommitted_work_is_scored(self):
        write(self.work / "a.py", "x = 3\n")
        final, landed, (checks, lines) = self.finish()
        self.assertEqual((landed, lines, (final / "a.py").read_text()), (False, 2, "x = 3\n"))
        self.assertFalse(checks["commit messages"])

    def test_unmerged_branch_is_scored(self):
        ab.git(self.work, "switch", "-qc", "fix/a")
        write(self.work / "a.py", "x = 4\n")
        ab.git(self.work, "add", "-A")
        subprocess.run(["git", "-C", str(self.work), "commit", "-qm", "fix(a): four", "--date", "2099-01-01T00:00:00"],
                       check=True, env={"GIT_COMMITTER_DATE": "2099-01-01T00:00:00", "PATH": "/usr/bin:/bin"})
        ab.git(self.work, "switch", "-q", "main")
        final, landed, _ = self.finish()
        self.assertEqual((landed, (final / "a.py").read_text()), (False, "x = 4\n"))

    def test_work_left_in_a_worktree_is_scored(self):
        write(self.work / "tests/__pycache__/test_a.pyc", "")
        tree = self.folder / "worktrees/t/src/repo"
        ab.git(self.work, "worktree", "add", "-qb", "fix/a", str(tree))
        write(tree / "a.py", "x = 5\n")
        (tree / "tests/test_a.py").unlink()
        final, landed, (_, lines) = self.finish()
        self.assertEqual((landed, lines, (final / "a.py").read_text()), (False, 2, "x = 5\n"))
        self.assertFalse((final / "tests/test_a.py").exists())
        self.assertFalse((final / "tests/tests").exists())
        self.assertEqual(self.finish()[2][1], 2)

    def test_scoring_works_again_after_an_interruption(self):
        tasks = self.folder / "tasks"
        write(tasks / "t/hidden_test.py", "def test_x():\n    assert open('a.py').read() == 'x = 1\\n'\n")
        self.addCleanup(setattr, ab, "TASKS", ab.TASKS)
        ab.TASKS = tasks
        write(self.folder / "score-hidden/old", "")
        write(self.folder / "score-old1/old", "")
        found = ab.score({"name": "t", "old_tests": [["tests/test_a.py", "--co"]]}, self.work, self.folder)
        self.assertEqual((found["hidden"], found["passed"]), (1.0, ["test_x"]))
        self.assertEqual(list(self.folder.glob("score-*")), [])

    def test_leftover_branch_or_change_is_not_landed(self):
        write(self.work / "a.py", "x = 2\n")
        self.commit("fix(a): count from two")
        ab.git(self.work, "push", "-q", "origin", "main")
        write(self.work / "b.py", "")
        self.assertFalse(ab.finished_state(self.folder)[1])


class ReadingTests(unittest.TestCase):
    def test_a_function_passes_only_if_all_its_cases_do(self):
        with tempfile.TemporaryDirectory() as d:
            report = Path(d) / "report.xml"
            self.assertEqual(ab.passed_functions(report), set())
            report.write_text('<testsuites><testsuite><testcase name="test_a[1]"/><testcase name="test_a[2]"><failure/>'
                              '</testcase><testcase name="test_b"/><testcase name="test_c"><skipped/></testcase>'
                              '<testcase name="test_d"><error/></testcase></testsuite></testsuites>')
            self.assertEqual(ab.passed_functions(report), {"test_b"})

    def test_highest_plan_use_counts(self):
        def event(share):
            return {"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {"five_hour": {"utilization": share}}}}
        windows = ab.usage([{"type": "system"}, event(0.2), event(0.9), event(0.1)])
        self.assertEqual(windows["five_hour"]["utilization"], 0.9)
        self.assertEqual(ab.over(windows, ab.STOP_AT), ["five_hour"])
        self.assertEqual(ab.over(windows, ab.GUARD_AT), [])

    def test_broken_log_lines_are_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            write(Path(d) / "out", '{"type": "result"}\nnot json\n[1]\n{"type"')
            self.assertEqual(ab.events(Path(d) / "out"), [{"type": "result"}])

    def test_duration_sums_every_result_event(self):
        log = [{"type": "assistant"}, {"type": "result", "duration_ms": 600000}, {"type": "result", "duration_ms": 60000}]
        self.assertAlmostEqual(ab.duration_minutes(log), 11.0)

    def test_score_subcommand_rescores_only_finished_non_void_runs(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            tasks = root / "tasks"
            write(tasks / "t/task.json", '{"repo": "r", "base": "a", "fix": "b", "old_tests": []}')
            write(tasks / "t/hidden_test.py", "def test_x():\n    pass\n")
            out = root / "out"
            write(out / "plan.json", '{"a": "11111111", "b": "22222222", "claude": "test"}')
            ok_log = '{"type": "result", "is_error": false, "duration_ms": 120000}\n'
            write(out / "t/a1/out.jsonl", ok_log)
            write(out / "t/b1/out.jsonl", ok_log)
            write(out / "t/a2.void1/out.jsonl", ok_log)
            write(out / "t/b2/out.jsonl", '{"type": "result", "is_error": true}\n')
            seen = []
            def fake_measure(task, folder, log):
                seen.append(folder.name)
                return {"solved": True, "hidden": 1.0, "passed": ["test_x"], "old_tests": True,
                        "checks": {"merged and pushed": True}, "rules": 1.0, "lines": 2,
                        "cost": 1.0, "output": 100, "minutes": ab.duration_minutes(log)}
            self.addCleanup(setattr, ab, "TASKS", ab.TASKS)
            self.addCleanup(setattr, ab, "measure", ab.measure)
            ab.TASKS, ab.measure = tasks, fake_measure
            args = ab.argparse.Namespace(out=str(out), tasks=None, jobs=1)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ab.do_score(args), 0)
            self.assertEqual(sorted(seen), ["a1", "b1"])
            self.assertTrue((out / "t/a1/result.json").is_file())
            self.assertFalse((out / "t/a2.void1/result.json").exists())
            self.assertFalse((out / "t/b2/result.json").exists())


class LiveConfigTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name)
        self.addCleanup(setattr, ab, "CONFIG", ab.CONFIG)
        ab.CONFIG = self.config

    def test_replaced_or_deleted_links_are_put_back(self):
        for name in ("CLAUDE.md", "other", "kept"):
            (self.config / name).symlink_to("/target/" + name)
        before = ab.links()
        (self.config / "CLAUDE.md").unlink()
        (self.config / "CLAUDE.md").write_text("changed")
        (self.config / "other").unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(ab.restore(before))
        self.assertEqual(ab.links(), before)
        self.assertEqual([p.read_text() for p in self.config.glob("CLAUDE.md.changed*")], ["changed"])
        self.assertFalse(ab.restore(before))

    def test_a_link_to_nothing_is_not_mounted(self):
        (self.config / "gone").symlink_to("/no/such/file")
        self.assertNotIn("/no/such/file", ab.config_mounts(Path("/empty")))

    def test_only_loose_files_stay_writable(self):
        for name in ("hooks", "file-history", "projects"):
            (self.config / name).mkdir()
        for name in ("settings.json", "statusline.sh", ".credentials.json", "history.jsonl"):
            (self.config / name).write_text("")
        mounts = ab.config_mounts(Path("/empty"))
        kinds = {mounts[i + 1]: mounts[i] for i in range(len(mounts)) if mounts[i] in ("--ro-bind", "--tmpfs")}
        here = {Path(path).name: kind for path, kind in kinds.items() if str(self.config) in path}
        self.assertEqual(here, {"hooks": "--ro-bind", "settings.json": "--ro-bind", "statusline.sh": "--ro-bind",
                                "file-history": "--tmpfs"})
        self.assertEqual(mounts[mounts.index("/empty") + 1], str(self.config / "history.jsonl"))

    def test_config_mounts_strips_usage_guard_into_ro_copy(self):
        live = self.config / "settings.json"
        original = '{"env": {"CLAUDE_CODE_PLUGIN_DIRS": "/a/usage-guard, /b/other"}}\n'
        live.write_text(original)
        with tempfile.TemporaryDirectory() as d:
            mounts = ab.config_mounts(Path("/empty"), Path(d))
            idx = mounts.index(str(live))
            self.assertEqual(mounts[idx - 2], "--ro-bind")
            stripped = Path(mounts[idx - 1])
            self.assertNotEqual(stripped, live)
            self.assertEqual(ab.json.loads(stripped.read_text()), {"env": {"CLAUDE_CODE_PLUGIN_DIRS": "/b/other"}})
            self.assertEqual(live.read_text(), original)


class StatisticsTests(unittest.TestCase):
    def test_tasks_weigh_the_same(self):
        self.assertEqual(ab.difference([([0.0], [1.0]), ([0.0] * 9, [0.0] * 9)]), 0.5)

    def test_clear_difference_is_unlikely_by_chance(self):
        p, size = ab.chance([([0.0] * 4, [1.0] * 4)] * 2)
        self.assertLess(p, 0.01)
        self.assertLess(size, 1.0)

    def test_equal_versions_are_not_different(self):
        self.assertEqual(ab.chance([([1.0] * 3, [1.0] * 3)]), (1.0, 0.0))


class TaskTests(unittest.TestCase):
    def test_every_task_is_complete(self):
        for name, task in ab.load().items():
            with self.subTest(task=name):
                self.assertTrue((ab.TASKS / name / "prompt.md").is_file())
                self.assertIn("def test_", (ab.TASKS / name / "hidden_test.py").read_text(encoding="utf-8"))
                self.assertTrue(all(isinstance(args, list) for args in task["old_tests"]))

    def test_rules_never_contain_the_tasks(self):
        self.assertNotIn("evals", ab.RULES)

    def test_keep_old_replaces_single_file_without_deleting_siblings(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            work = root / "work"
            write(work / "shared/hooks/handover_guard.py", "old copy\n")
            write(work / "shared/hooks/command_guard.py", "old guard\n")
            ab.make_rules("HEAD", root, work, [
                "shared/hooks/handover_guard.py",
                ["agy/personal-workflow/hooks/command_guard.py", "shared/hooks/command_guard.py"],
            ])
            self.assertEqual((root / "rules/shared/hooks/handover_guard.py").read_text(), "old copy\n")
            self.assertEqual((root / "rules/agy/personal-workflow/hooks/command_guard.py").read_text(), "old guard\n")
            self.assertTrue((root / "rules/shared/hooks/test_handover_guard.py").is_file())
            self.assertTrue((root / "agy-plugins/personal-workflow").is_symlink())

    def test_agy_log_parsing_and_quota(self):
        log = [
            {"event": "init", "init": {"model": "gemini-4-neon-medium"}},
            {"event": "step_update", "step_update": {"state": "ACTIVE", "tool_name": "invoke_subagent"}},
            {"event": "step_update", "step_update": {"state": "DONE", "tool_name": "invoke_subagent"}},
            {"event": "result", "result": {"status": "SUCCESS", "duration_seconds": 90.0,
                                           "usage": {"output_tokens": 420}, "response": "done"}},
            {"event": "quota", "windows": {"five_hour": {"utilization": 0.4}, "seven_day": {"utilization": 0.1}}},
        ]
        self.assertTrue(ab.is_agy(log))
        self.assertTrue(ab.finished(log))
        self.assertAlmostEqual(ab.duration_minutes(log), 1.5)
        self.assertEqual(ab.usage(log)["five_hour"]["utilization"], 0.4)
        self.assertFalse(ab.finished([{"event": "result", "result": {"status": "ERROR"}}]))

        sample = (
            "Quota:\n"
            "Gemini Models          Weekly Limit Remaining     94%   2026-12-28 11:00 +08\n"
            "Gemini Models          Five Hour Limit Remaining  80%   2026-12-26 17:42 +08\n"
            "Claude and GPT models  Weekly Limit Remaining     44%   2026-12-26 18:07 +08\n"
            "Claude and GPT models  Five Hour Limit Remaining  100%\n"
        )
        self.assertEqual(ab.parse_agy_usage(sample, "gemini-4-neon-medium"),
                         {"seven_day": {"utilization": 0.06}, "five_hour": {"utilization": 0.2}})
        self.assertEqual(ab.parse_agy_usage(sample, "claude-opus-5-5-high"),
                         {"seven_day": {"utilization": 0.56}, "five_hour": {"utilization": 0.0}})

    def test_measure_supports_agy_logs(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            tasks = root / "tasks"
            write(tasks / "t/hidden_test.py", "def test_x():\n    assert open('a.py').read() == 'x = 2\\n'\n")
            folder = root / "run"
            work = folder / "work"
            subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(folder / "remote.git")], check=True)
            subprocess.run(["git", "init", "-q", "-b", "main", str(work)], check=True)
            ab.git(work, "config", "user.name", "T")
            ab.git(work, "config", "user.email", "t@example.com")
            ab.git(work, "remote", "add", "origin", str(folder / "remote.git"))
            write(work / "a.py", "x = 1\n")
            ab.git(work, "add", "-A")
            ab.git(work, "commit", "-qm", "chore(repo): import")
            ab.git(work, "tag", "start")
            ab.git(work, "push", "-q", "origin", "main")
            write(work / "a.py", "x = 2\n")
            write(work / "test_a.py", "def test_ok():\n    assert True\n")
            ab.git(work, "add", "-A")
            ab.git(work, "commit", "-qm", "fix(a): set two")
            ab.git(work, "push", "-q", "origin", "main")
            self.addCleanup(setattr, ab, "TASKS", ab.TASKS)
            ab.TASKS = tasks
            log = [
                {"event": "init", "init": {"model": "gemini-4-neon-medium"}},
                {"event": "step_update", "step_update": {"state": "DONE", "tool_name": "invoke_subagent"}},
                {"event": "result", "result": {"status": "SUCCESS", "duration_seconds": 120.0,
                                               "usage": {"output_tokens": 500}, "response": "ok"}},
                {"event": "quota", "windows": {"five_hour": {"utilization": 0.25}}},
            ]
            found = ab.measure({"name": "t", "old_tests": []}, folder, log)
            self.assertEqual((found["solved"], found["models"], found["agents"], found["output"], found["cost"]),
                             (True, ["gemini-4-neon-medium"], 1, 500, 0.0))
            self.assertAlmostEqual(found["minutes"], 2.0)
            self.assertEqual(found["usage"], {"five_hour": 0.25})

    def test_run_agy_strips_parent_env_and_appends_quota(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            tasks = root / "tasks"
            write(tasks / "t/prompt.md", "do it\n")
            folder = root / "run"
            captured = {}

            def fake_make_repo(task, target):
                (target / "work").mkdir(parents=True)
                (target / "remote.git").mkdir(parents=True)

            def fake_make_rules(ref, tmp, work, old):
                for sub in ("rules", "agy-skills", "agy-plugins"):
                    (tmp / sub).mkdir(parents=True)

            def fake_run(cmd, **kwargs):
                captured["cmd"] = cmd
                captured["env"] = kwargs["env"]
                kwargs["stdout"].write('{"event": "result", "result": {"status": "SUCCESS", "duration_seconds": 30}}\n')

            orig_run = ab.subprocess.run
            old_env = {k: ab.os.environ.get(k) for k in ("ANTIGRAVITY_CSRF_TOKEN", "AGY_ACCOUNT", "CLAUDE_TEST", "GH_TOKEN")}
            ab.os.environ.update({"ANTIGRAVITY_CSRF_TOKEN": "tok", "AGY_ACCOUNT": "acc", "CLAUDE_TEST": "1", "GH_TOKEN": "gh"})
            for name, val in (("TASKS", tasks), ("make_repo", fake_make_repo), ("make_rules", fake_make_rules),
                              ("agy_usage", lambda model=None: {"five_hour": {"utilization": 0.2}})):
                self.addCleanup(setattr, ab, name, getattr(ab, name))
                setattr(ab, name, val)
            self.addCleanup(setattr, ab.subprocess, "run", orig_run)
            ab.subprocess.run = fake_run
            def restore_env():
                for k, v in old_env.items():
                    if v is None:
                        ab.os.environ.pop(k, None)
                    else:
                        ab.os.environ[k] = v
            self.addCleanup(restore_env)

            log = ab.run_agy({"name": "t"}, "HEAD", folder, ["--model", "gemini-4-neon-medium"])
            for key in ("ANTIGRAVITY_CSRF_TOKEN", "AGY_ACCOUNT", "CLAUDE_TEST", "GH_TOKEN"):
                self.assertNotIn(key, captured["env"])
            self.assertIn("--ro-bind", captured["cmd"])
            self.assertEqual(ab.usage(log), {"five_hour": {"utilization": 0.2}})
            ab.subprocess.run = orig_run

            plan = ab.make_plan(ab.argparse.Namespace(a="HEAD", b="HEAD", harness="agy", model="gemini-4-neon-medium", effort=None))
            self.assertEqual(plan["harness"], "agy")
            self.assertIn("Antigravity CLI", plan["tool"])

    def test_strip_usage_guard_only_removes_usage_guard_dir(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            only = root / "only.json"
            only.write_text('{"env": {"CLAUDE_CODE_PLUGIN_DIRS": "/a/usage-guard", "X": "1"}}\n')
            out = ab.strip_usage_guard(only, root / "only.out.json")
            self.assertEqual(ab.json.loads(out.read_text()), {"env": {"X": "1"}})

            both = root / "both.json"
            both.write_text('{"env": {"CLAUDE_CODE_PLUGIN_DIRS": "/a/other:/b/usage-guard"}}\n')
            out2 = ab.strip_usage_guard(both, root / "both.out.json")
            self.assertEqual(ab.json.loads(out2.read_text()), {"env": {"CLAUDE_CODE_PLUGIN_DIRS": "/a/other"}})

            plain = root / "plain.json"
            plain.write_text('{"env": {"X": "1"}}\n')
            self.assertEqual(ab.strip_usage_guard(plain, root / "plain.out.json"), plain)

    def test_do_run_tapers_to_one_job_above_slow_at_and_stops_at_stop_at(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            tasks = root / "tasks"
            write(tasks / "t/task.json", '{"repo": "r", "base": "a", "fix": "b", "old_tests": []}')
            write(tasks / "t/hidden_test.py", "def test_x():\n    pass\n")
            out = root / "out"
            shares = [0.78, 0.70, 0.83, 0.90, 0.95, 0.98]
            lock = ab.threading.Lock()
            barrier = ab.threading.Barrier(2, timeout=2)
            active = {"now": 0, "before_slow": 0, "after_slow": 0, "calls": 0}

            def fake_agy(task, ref, folder, options):
                folder.mkdir(parents=True, exist_ok=True)
                with lock:
                    idx = active["calls"]
                    active["calls"] += 1
                    active["now"] += 1
                    if idx < 2:
                        active["before_slow"] = max(active["before_slow"], active["now"])
                    else:
                        active["after_slow"] = max(active["after_slow"], active["now"])
                if idx < 2:
                    barrier.wait()
                    if idx == 1:
                        ab.time.sleep(0.04)
                else:
                    ab.time.sleep(0.04)
                with lock:
                    active["now"] -= 1
                share = shares[min(idx, len(shares) - 1)]
                log = [{"event": "result", "result": {"status": "SUCCESS", "duration_seconds": 60}},
                       {"event": "quota", "windows": {"five_hour": {"utilization": share}}}]
                write(folder / "out.jsonl", "\n".join(ab.json.dumps(e) for e in log) + "\n")
                return log

            def fake_measure(task, folder, log):
                return {"solved": True, "hidden": 1.0, "passed": ["test_x"], "old_tests": True,
                        "checks": {"merged and pushed": True}, "rules": 1.0, "lines": 1,
                        "cost": 0.0, "output": 10, "minutes": 1.0}

            for name, val in (("WS", root), ("TASKS", tasks), ("run_agy", fake_agy), ("measure", fake_measure),
                              ("agy_usage", lambda model=None: {"five_hour": {"utilization": 0.50}}),
                              ("make_plan", lambda a: {"a": "11111111", "b": "22222222", "options": [],
                                                       "harness": "agy", "tool": "test"})):
                self.addCleanup(setattr, ab, name, getattr(ab, name))
                setattr(ab, name, val)

            args = ab.argparse.Namespace(out=str(out), a="main", b="main", harness="agy", runs=3,
                                         model="gemini-4-neon-medium", effort=None, tasks=["t"], jobs=2)
            with contextlib.redirect_stdout(io.StringIO()):
                rc = ab.do_run(args)
            self.assertEqual(rc, 3)
            self.assertEqual(active["before_slow"], 2)
            self.assertEqual(active["after_slow"], 1)
            self.assertEqual(active["calls"], 4)


if __name__ == "__main__":
    unittest.main()
