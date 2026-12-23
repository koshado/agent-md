import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import review_prep as rp


def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class ReviewPrepTests(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="review_prep_test_")
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "Test")
        os.makedirs(os.path.join(self.repo, "tests"))
        with open(os.path.join(self.repo, "app.py"), "w", encoding="utf-8") as f:
            f.write("x = 1\n")
        with open(os.path.join(self.repo, "tests", "test_app.py"), "w", encoding="utf-8") as f:
            f.write("assert True\n")
        with open(os.path.join(self.repo, "README.md"), "w", encoding="utf-8") as f:
            f.write("# App\n\n## What can break\n- When touching X, check Y.\n\n## Usage\nRun it.\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "chore: init")
        git(self.repo, "switch", "-c", "feat/demo")

    def tearDown(self):
        shutil.rmtree(self.repo, ignore_errors=True)

    def static_errors_of(self, path, text):
        with open(os.path.join(self.repo, path), "w", encoding="utf-8") as f:
            f.write(text)
        return rp.collect(self.repo)["static_errors"]

    def test_every_way_to_skip_a_test_is_an_error(self):
        for line in (
            "@unittest.skipIf(True, 'x')", "@unittest.skipUnless(False, 'x')", "@pytest.mark" + ".skipif(True)", "self.skip" + "Test('x')",
            "raise unittest.Skip" + "Test('x')", "pytest." + "skip('x')",
            "@skip" + "If(True, 'x')", "@expected" + "Failure", "TEST(A, DISABLED" + "_Foo) {", "GTEST" + "_SKIP();",
            "pytestmark = pytest.mark" + ".skip(reason='x')", "pytest.param(1, marks=pytest.mark" + ".xfail)",
            "pytest.importor" + "skip('cv2')", "raise Skip" + "Test",
        ):
            with self.subTest(line=line):
                errors = self.static_errors_of("tests/test_new.py", "assert True\n# x\n" + line + "\n")
                self.assertTrue(any("added test skip/sleep" in e for e in errors), errors)

    def test_conflict_marker_is_an_error_in_any_file(self):
        self.assertTrue(any("conflict marker" in e for e in self.static_errors_of("a.cpp", "<<<<<<< HEAD\nint a;\n")))
        self.assertEqual(self.static_errors_of("a.cpp", "std::cout << a;\n"), [])

    def test_python_38_breakers_are_errors(self):
        for text in (
            "def f(x: list[int]):\n    pass\n", "def f() -> dict[str, int]:\n    pass\n", "def f(*a: list[int]):\n    pass\n",
            "x: list[int] = []\n", "class A:\n    x: dict[str, int]\n",
            "def f():\n    class A:\n        x: list[int]\n",
        ):
            self.assertTrue(any("builtin generic" in e for e in self.static_errors_of("b.py", text)), text)
        match = "match x:\n    case 1:\n        pass\n"
        self.assertTrue(any("match statement" in e for e in self.static_errors_of("b.py", match)))
        self.assertTrue(any("PEP 604" in e for e in self.static_errors_of("b.py", "class A:\n    x: int | None\n")))
        self.assertEqual(self.static_errors_of("b.py", "def f():\n    x: list[int] = []\n"), [])
        future = "from __future__ import annotations\n\n\ndef f(x: list[int]):\n    pass\n"
        self.assertEqual(self.static_errors_of("b.py", future), [])

    def test_files_in_a_new_folder_are_checked(self):
        os.makedirs(os.path.join(self.repo, "pkg"))
        errors = self.static_errors_of("pkg/new.py", "def f(:\n")
        self.assertTrue(any("syntax error" in e for e in errors), errors)

    def test_locks_threads_and_shell_calls_need_a_reviewer(self):
        for path, line in (
            ("a.cpp", "std::shared_mutex m;"), ("a.cpp", "std::scoped_lock l(m);"), ("a.cpp", "std::condition_variable c;"),
            ("b.py", "threading.Thread(target=f)"), ("b.py", "os.system('ls')"),
        ):
            with self.subTest(line=line):
                self.static_errors_of(path, line + "\n")
                self.assertEqual(rp.collect(self.repo)["review_tier"], "DIFF_REVIEWER")
                os.remove(os.path.join(self.repo, path))

    def test_small_clean_code_change_gets_self_tier(self):
        with open(os.path.join(self.repo, "app.py"), "w", encoding="utf-8") as f:
            f.write("x = 2\n")
        with open(os.path.join(self.repo, "new_helper.py"), "w", encoding="utf-8") as f:
            f.write("y = 3\n")
        info = rp.collect(self.repo)
        self.assertEqual(info["review_tier"], "SELF")
        self.assertFalse(info["existing_tests_modified"])
        self.assertEqual(info["what_can_break_modified"], [])
        self.assertEqual(info["static_errors"], [])
        self.assertEqual(info["changed_files"], ["M app.py"])
        self.assertEqual(info["untracked_files"], ["new_helper.py"])

    def test_docs_only_gets_skip_tier_and_flags_slop_warning(self):
        with open(os.path.join(self.repo, "notes.md"), "w", encoding="utf-8") as f:
            f.write("# Notes\nKeep the What can break section intact.\nWe leverage this tool.\n")
        git(self.repo, "add", "notes.md")
        info = rp.collect(self.repo)
        self.assertEqual(info["review_tier"], "SKIP")
        self.assertIsNone(info["review_effort"])
        self.assertEqual(info["what_can_break_modified"], [])
        self.assertEqual(len(info["static_warnings"]), 1)
        self.assertIn("leverage", info["static_warnings"][0])

    def test_agent_rule_text_gets_self_tier(self):
        for path in (
            "CLAUDE.md", "ws/AGENTS.md", "guides/CODING_RULES.md", "shared/skills/feature/SKILL.md",
            "shared/skills/feature/references/steps.md", "claude/agents/Explore.md", "agy/rules/routing.md",
        ):
            with self.subTest(path=path):
                full = os.path.join(self.repo, path)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                self.static_errors_of(path, "- Never do X.\n")
                self.assertEqual(rp.collect(self.repo)["review_tier"], "SELF")
                os.remove(full)

    def test_plain_docs_keep_skip_tier(self):
        for path in ("docs/agents.txt", "docs/skills.md", "guides/ENGINEERING_GUIDE_CPP.md"):
            with self.subTest(path=path):
                full = os.path.join(self.repo, path)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                self.static_errors_of(path, "Some text.\n")
                self.assertEqual(rp.collect(self.repo)["review_tier"], "SKIP")
                os.remove(full)

    def test_renaming_agent_rules_to_a_plain_doc_gets_self_tier(self):
        with open(os.path.join(self.repo, "CLAUDE.md"), "w", encoding="utf-8") as f:
            f.write("".join("- Rule %d.\n" % i for i in range(12)))
        git(self.repo, "add", "CLAUDE.md")
        git(self.repo, "commit", "-m", "docs: add rules")
        git(self.repo, "switch", "-c", "docs/retire-rules")
        git(self.repo, "mv", "CLAUDE.md", "old_notes.md")
        self.assertEqual(rp.collect(self.repo, base="feat/demo")["review_tier"], "SELF")

    def test_detects_modified_existing_test_and_hazard_section(self):
        with open(os.path.join(self.repo, "tests", "test_app.py"), "w", encoding="utf-8") as f:
            f.write("@unittest.skip('flaky')\ndef test_x(): pass\n")
        with open(os.path.join(self.repo, "README.md"), "w", encoding="utf-8") as f:
            f.write("# App\n\n## What can break\n- Changed line.\n\n## Usage\nRun it.\n")
        info = rp.collect(self.repo)
        self.assertEqual(info["review_tier"], "DIFF_REVIEWER")
        self.assertTrue(info["existing_tests_modified"])
        self.assertEqual(info["modified_test_paths"], ["M tests/test_app.py"])
        self.assertEqual(info["what_can_break_modified"], ["README.md"])
        self.assertTrue(any("skip" in e for e in info["static_errors"]))

    def test_adding_new_test_does_not_flag_existing_tests_modified(self):
        with open(os.path.join(self.repo, "tests", "test_new.py"), "w", encoding="utf-8") as f:
            f.write("assert True\n")
        git(self.repo, "add", "tests/test_new.py")
        git(self.repo, "commit", "-m", "test: add new test")
        info = rp.collect(self.repo)
        self.assertFalse(info["existing_tests_modified"])
        self.assertEqual(info["review_tier"], "SELF")

    def test_appending_to_existing_test_keeps_self_tier(self):
        with open(os.path.join(self.repo, "app.py"), "w", encoding="utf-8") as f:
            f.write("\n".join("v_%d = %d" % (i, i) for i in range(30)) + "\n")
        with open(os.path.join(self.repo, "tests", "test_app.py"), "a", encoding="utf-8") as f:
            f.write("def test_more():\n    assert 2 == 2\n")
        info = rp.collect(self.repo)
        self.assertFalse(info["existing_tests_modified"])
        self.assertEqual(info["modified_test_paths"], [])
        self.assertEqual(info["review_tier"], "SELF")

    def test_additive_skip_in_existing_test_still_flags_modified_and_error(self):
        with open(os.path.join(self.repo, "tests", "test_app.py"), "w", encoding="utf-8") as f:
            f.write("@unittest.skip('flaky')\nassert True\n")
        info = rp.collect(self.repo)
        self.assertTrue(info["existing_tests_modified"])
        self.assertEqual(info["modified_test_paths"], ["M tests/test_app.py"])
        self.assertEqual(info["review_tier"], "DIFF_REVIEWER")
        self.assertTrue(any("skip" in e for e in info["static_errors"]))

    def test_modifying_existing_assertion_flags_modified_without_static_error(self):
        with open(os.path.join(self.repo, "tests", "test_app.py"), "w", encoding="utf-8") as f:
            f.write("assert 1 == 1\n")
        info = rp.collect(self.repo)
        self.assertTrue(info["existing_tests_modified"])
        self.assertEqual(info["modified_test_paths"], ["M tests/test_app.py"])
        self.assertEqual(info["review_tier"], "DIFF_REVIEWER")
        self.assertEqual(info["review_effort"], "high")
        self.assertEqual(info["static_errors"], [])

    def test_weaken_patterns_fail_static_checks_on_new_and_untracked_tests(self):
        with open(os.path.join(self.repo, "tests", "test_staged.py"), "w", encoding="utf-8") as f:
            f.write("@pytest.mark.xfail\ndef test_a(): pass\n")
        git(self.repo, "add", "tests/test_staged.py")
        with open(os.path.join(self.repo, "tests", "test_untracked.py"), "w", encoding="utf-8") as f:
            f.write("@unittest.expectedFailure\ndef test_b(): pass\n")
        with open(os.path.join(self.repo, "tests", "test_sleep.py"), "w", encoding="utf-8") as f:
            f.write("import time\ndef test_c():\n    " + "time." + "sleep(0.1)\n")
        info = rp.collect(self.repo)
        self.assertFalse(info["existing_tests_modified"])
        joined = "\n".join(info["static_errors"])
        self.assertIn("test_staged.py", joined)
        self.assertIn("xfail", joined)
        self.assertIn("test_untracked.py", joined)
        self.assertIn("expectedFailure", joined)
        self.assertIn("test_sleep.py", joined)
        self.assertIn("time.sleep", joined)

    def test_cmake_pytest_and_pyproject_are_high_risk_not_tests(self):
        for cfg in ("CMakeLists.txt", "pytest.ini", "pyproject.toml"):
            with open(os.path.join(self.repo, cfg), "w", encoding="utf-8") as f:
                f.write("# base\n")
        git(self.repo, "add", "CMakeLists.txt", "pytest.ini", "pyproject.toml")
        git(self.repo, "commit", "-m", "build: add cmake, pytest and pyproject config")
        for idx, cfg in enumerate(("CMakeLists.txt", "pytest.ini", "pyproject.toml")):
            branch = "feat/build-cfg-%d" % idx
            git(self.repo, "switch", "-c", branch, "feat/demo")
            with open(os.path.join(self.repo, cfg), "a", encoding="utf-8") as f:
                f.write("extra = 1\n")
            with open(os.path.join(self.repo, "app.py"), "w", encoding="utf-8") as f:
                f.write("\n".join("v_%d = %d" % (i, i) for i in range(rp.UNTESTED_CODE_MAX_LINES + 1)) + "\n")
            info = rp.collect(self.repo, base="feat/demo")
            self.assertFalse(info["existing_tests_modified"], cfg)
            self.assertEqual(info["review_tier"], "DIFF_REVIEWER", cfg)
            self.assertTrue(any(cfg in r for r in info["tier_reasons"]), cfg)
            self.assertTrue(any("no tests" in r for r in info["tier_reasons"]), cfg)
            git(self.repo, "add", cfg, "app.py")
            git(self.repo, "commit", "-m", "build: edit %s" % cfg)

    def test_detects_deleted_hazard_doc_and_renamed_test(self):
        git(self.repo, "rm", "README.md")
        git(self.repo, "mv", "tests/test_app.py", "misc_helper.py")
        info = rp.collect(self.repo)
        self.assertEqual(info["what_can_break_modified"], ["README.md"])
        self.assertTrue(info["existing_tests_modified"])
        self.assertEqual(info["modified_test_paths"], ["R100 tests/test_app.py -> misc_helper.py"])
        self.assertEqual(info["review_tier"], "DIFF_REVIEWER")

    def test_detects_renamed_md_dropping_hazard_section(self):
        # Give README enough shared lines so git detects a rename (R) rather than D + A.
        body = "\n".join("Line %d of stable documentation." % i for i in range(12)) + "\n"
        with open(os.path.join(self.repo, "README.md"), "w", encoding="utf-8") as f:
            f.write("# App\n\n## What can break\n- Touching X breaks Y.\n\n## Usage\n" + body)
        git(self.repo, "add", "README.md")
        git(self.repo, "commit", "-m", "docs: add usage body")
        git(self.repo, "switch", "-c", "feat/rename-doc")
        git(self.repo, "mv", "README.md", "GUIDE.md")
        with open(os.path.join(self.repo, "GUIDE.md"), "w", encoding="utf-8") as f:
            f.write("# App\n\n## Usage\n" + body)
        git(self.repo, "add", "GUIDE.md")
        info = rp.collect(self.repo, base="feat/demo")
        self.assertEqual(info["what_can_break_modified"], ["README.md -> GUIDE.md"])
        self.assertEqual(info["review_tier"], "DIFF_REVIEWER")
        self.assertEqual(info["review_effort"], "high")

    def test_high_risk_primitive_and_untested_code_force_diff_reviewer(self):
        with open(os.path.join(self.repo, "app.py"), "w", encoding="utf-8") as f:
            f.write("import subprocess\nsubprocess.run(['true'])\n")
        info = rp.collect(self.repo)
        self.assertEqual(info["review_tier"], "DIFF_REVIEWER")
        self.assertEqual(info["review_effort"], "high")
        self.assertTrue(any("subprocess." in r for r in info["tier_reasons"]))

        with open(os.path.join(self.repo, "app.py"), "w", encoding="utf-8") as f:
            f.write("\n".join("v_%d = %d" % (i, i) for i in range(rp.UNTESTED_CODE_MAX_LINES + 1)) + "\n")
        info2 = rp.collect(self.repo)
        self.assertEqual(info2["review_tier"], "DIFF_REVIEWER")
        self.assertEqual(info2["review_effort"], "medium")
        self.assertTrue(any("no tests" in r for r in info2["tier_reasons"]))

    def test_untested_thresholds_and_review_effort_tiers(self):
        # Exact cap (50 untested Python lines, without removing the existing line) stays SELF.
        with open(os.path.join(self.repo, "app.py"), "a", encoding="utf-8") as f:
            f.write("\n".join("v_%d = %d" % (i, i) for i in range(rp.UNTESTED_CODE_MAX_LINES)) + "\n")
        info_py_self = rp.collect(self.repo)
        self.assertEqual(info_py_self["review_tier"], "SELF")
        self.assertIsNone(info_py_self["review_effort"])

        # >6 small Python files with tests triggers DIFF_REVIEWER at medium effort.
        with open(os.path.join(self.repo, "tests", "test_extra.py"), "w", encoding="utf-8") as f:
            f.write("assert True\n")
        for i in range(rp.CODE_SELF_MAX_FILES + 1):
            with open(os.path.join(self.repo, "m%d.py" % i), "w", encoding="utf-8") as f:
                f.write("x = %d\n" % i)
        info_py_med = rp.collect(self.repo)
        self.assertEqual(info_py_med["review_tier"], "DIFF_REVIEWER")
        self.assertEqual(info_py_med["review_effort"], "medium")

        # Cleanup extra files and test exact C++ cap (25 -> SELF, 26 -> DIFF_REVIEWER high).
        os.remove(os.path.join(self.repo, "tests", "test_extra.py"))
        for i in range(rp.CODE_SELF_MAX_FILES + 1):
            os.remove(os.path.join(self.repo, "m%d.py" % i))
        with open(os.path.join(self.repo, "app.py"), "w", encoding="utf-8") as f:
            f.write("x = 1\n")
        with open(os.path.join(self.repo, "node.cpp"), "w", encoding="utf-8") as f:
            f.write("\n".join("int v_%d = %d;" % (i, i) for i in range(rp.UNTESTED_CPP_MAX_LINES)) + "\n")
        info_cpp_self = rp.collect(self.repo)
        self.assertEqual(info_cpp_self["review_tier"], "SELF")
        self.assertIsNone(info_cpp_self["review_effort"])

        with open(os.path.join(self.repo, "node.cpp"), "w", encoding="utf-8") as f:
            f.write("\n".join("int v_%d = %d;" % (i, i) for i in range(rp.UNTESTED_CPP_MAX_LINES + 1)) + "\n")
        info_cpp_high = rp.collect(self.repo)
        self.assertEqual(info_cpp_high["review_tier"], "DIFF_REVIEWER")
        self.assertEqual(info_cpp_high["review_effort"], "high")
        self.assertTrue(any("C/C++" in r and "no tests" in r for r in info_cpp_high["tier_reasons"]))

    def test_cpp_size_limit_sets_tier(self):
        with open(os.path.join(self.repo, "tests", "test_node.py"), "w", encoding="utf-8") as f:
            f.write("assert 1\n")
        git(self.repo, "add", "tests/test_node.py")
        for count, tier in ((rp.CPP_SELF_MAX_LINES, "SELF"), (rp.CPP_SELF_MAX_LINES + 1, "DIFF_REVIEWER")):
            with open(os.path.join(self.repo, "node.cpp"), "w", encoding="utf-8") as f:
                f.write("\n".join("int v_%d = %d;" % (i, i) for i in range(count)) + "\n")
            git(self.repo, "add", "node.cpp")
            self.assertEqual(rp.collect(self.repo)["review_tier"], tier, "%d C++ lines" % count)

    def test_file_and_code_caps_set_tier(self):
        with open(os.path.join(self.repo, "tests", "test_node.py"), "w", encoding="utf-8") as f:
            f.write("assert 1\n")
        git(self.repo, "add", "tests/test_node.py")
        for i in range(rp.CPP_SELF_MAX_FILES + 1):
            with open(os.path.join(self.repo, "n%d.cpp" % i), "w", encoding="utf-8") as f:
                f.write("int v = %d;\n" % i)
            git(self.repo, "add", "n%d.cpp" % i)
            tier = "SELF" if i + 1 <= rp.CPP_SELF_MAX_FILES else "DIFF_REVIEWER"
            self.assertEqual(rp.collect(self.repo)["review_tier"], tier, "%d C++ files" % (i + 1))
        for i in range(rp.CPP_SELF_MAX_FILES + 1):
            git(self.repo, "rm", "-q", "--cached", "n%d.cpp" % i)
            os.remove(os.path.join(self.repo, "n%d.cpp" % i))
        for count, tier in ((rp.CODE_SELF_MAX_LINES, "SELF"), (rp.CODE_SELF_MAX_LINES + 1, "DIFF_REVIEWER")):
            with open(os.path.join(self.repo, "big.py"), "w", encoding="utf-8") as f:
                f.write("\n".join("v_%d = %d" % (i, i) for i in range(count)) + "\n")
            git(self.repo, "add", "big.py")
            info = rp.collect(self.repo)
            self.assertEqual(info["review_tier"], tier, "%d code lines" % count)
            self.assertEqual(info["review_effort"], "high" if tier == "DIFF_REVIEWER" else None)

    def test_python38_compat_debug_leftover_and_commit_errors(self):
        with open(os.path.join(self.repo, "app.py"), "w", encoding="utf-8") as f:
            f.write("def f(x: int | None):\n    breakpoint()\n    return str(x).removeprefix('a')\n")
        git(self.repo, "add", "app.py")
        git(self.repo, "commit", "-m", "Bad Commit.")
        info = rp.collect(self.repo, py_target=(3, 8))
        joined = "\n".join(info["static_errors"])
        self.assertIn("PEP 604", joined)
        self.assertIn("removeprefix", joined)
        self.assertIn("debug leftover", joined)
        self.assertIn("Conventional Commits", joined)

        info311 = rp.collect(self.repo, py_target=(3, 11))
        joined311 = "\n".join(info311["static_errors"])
        self.assertNotIn("PEP 604", joined311)
        self.assertNotIn("removeprefix", joined311)

    def test_gate_command_pass_and_fail(self):
        info_ok = rp.collect(self.repo, gate_cmds=["python3 -c 'print(\"all green\")'"])
        self.assertEqual(info_ok["gate_results"][0]["returncode"], 0)
        self.assertEqual(info_ok["gate_results"][0]["output"], ["all green"])
        info_bad = rp.collect(self.repo, gate_cmds=["python3 -c 'import sys; print(\"boom\"); sys.exit(2)'"])
        self.assertEqual(info_bad["gate_results"][0]["returncode"], 2)
        self.assertEqual(info_bad["gate_results"][0]["output"], ["boom"])


if __name__ == "__main__":
    unittest.main()
