import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import bx_gate as bg


def write_exec(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def git(repo, *args):
    subprocess.run(["git", "-C", repo, *args], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class BxGateTests(unittest.TestCase):
    def setUp(self):
        self.ws = tempfile.mkdtemp(prefix="bx_gate_ws_")
        self.repo = os.path.join(self.ws, "src", "demo_pkg")
        os.makedirs(os.path.join(self.repo, "tests"))
        os.makedirs(os.path.join(self.ws, "build", "bxmw"))
        os.makedirs(os.path.join(self.ws, "build", "demo_pkg"))

        with open(os.path.join(self.repo, "helper.py"), "w", encoding="utf-8") as f:
            f.write("def add(a, b):\n    return a + b\n")
        with open(os.path.join(self.repo, "tests", "test_helper.py"), "w", encoding="utf-8") as f:
            f.write("import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): self.assertEqual(2, 2)\n")
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "Test")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "chore: init")
        git(self.repo, "switch", "-c", "fix/tiny")

        with open(os.path.join(self.ws, "build", "setup.sh"), "w", encoding="utf-8") as f:
            f.write(
                'export BX_SOURCE_DIR="%s"\n'
                'export BX_PREFIX_PATH="%s/build"\n'
                'alias bxbuild="%s/build/bxmw/fake_build"\n'
                'alias bxclangformat="%s/build/bxmw/fake_fmt"\n'
                % (self.ws, self.ws, self.ws, self.ws)
            )
        write_exec(
            os.path.join(self.ws, "build", "bxmw", "compile_check_syntax"),
            "#!/bin/sh\n"
            '[ "$PWD" = "%s/src" ] || { echo "WRONG_CWD:$PWD"; exit 1; }\n'
            'echo "SYNTAX CHECK: PASS ($2)"\n' % self.ws,
        )
        write_exec(
            os.path.join(self.ws, "build", "bxmw", "fake_build"),
            "#!/bin/sh\n"
            'echo "[1/2] Building CXX object foo.o"\n'
            'echo "[2/2] Built target $1"\n',
        )
        write_exec(
            os.path.join(self.ws, "build", "bxmw", "fake_fmt"),
            "#!/bin/sh\necho \"formatted $1\"\n",
        )
        write_exec(
            os.path.join(self.ws, "build", "demo_pkg", "unit_test_demo"),
            "#!/bin/sh\n"
            'echo "[==========] Running 12 tests."\n'
            'echo "[       OK ] A.One (0 ms)"\n'
            'echo "[  PASSED  ] 12 tests."\n',
        )

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def test_full_gate_happy_path_and_compact_summaries(self):
        with open(os.path.join(self.repo, "helper.py"), "w", encoding="utf-8") as f:
            f.write("def add(a, b):\n    return a + b + 0\n")
        steps = bg.run_gate("demo_pkg", self.ws, do_format=True, proc_root=None)
        names = [s["name"] for s in steps]
        self.assertEqual(names, ["format", "build", "unit_test_demo", "py:tests"])
        for s in steps:
            self.assertEqual(s["returncode"], 0, "step %s failed: %s" % (s["name"], s["output"]))
        self.assertEqual(steps[2]["output"], ["[==========] Running 12 tests.", "[  PASSED  ] 12 tests."])

    def test_no_build_stops_when_syntax_fails(self):
        write_exec(
            os.path.join(self.ws, "build", "bxmw", "compile_check_syntax"),
            "#!/bin/sh\necho 'VIOLATION: raw std::vector'\nexit 1\n",
        )
        steps = bg.run_gate("demo_pkg", self.ws, do_build=False, proc_root=None)
        self.assertEqual([s["name"] for s in steps], ["syntax"])
        self.assertEqual(steps[0]["returncode"], 1)

    def write_fake_cmake(self, targets=("unit_test_demo",)):
        log = os.path.join(self.ws, "cmake_args.log")
        fake = os.path.join(self.ws, "fake_cmake")
        write_exec(fake, '#!/bin/sh\necho "$@" > %s\necho "[100%%] Built target all"\n' % log)
        build_dir = os.path.join(self.ws, "build", "demo_pkg")
        with open(os.path.join(build_dir, "CMakeCache.txt"), "w", encoding="utf-8") as f:
            f.write("CMAKE_COMMAND:INTERNAL=%s\n" % fake)
        with open(os.path.join(build_dir, "Makefile"), "w", encoding="utf-8") as f:
            f.write("".join("# Target rules for targets named %s\n\n" % t for t in targets))
        return log

    def cmake_args(self, log):
        with open(log, encoding="utf-8") as f:
            return f.read().split()

    def fake_proc_with_build(self):
        fake_proc = tempfile.mkdtemp(prefix="fake_proc_")
        self.addCleanup(shutil.rmtree, fake_proc, True)
        os.makedirs(os.path.join(fake_proc, "4242"))
        with open(os.path.join(fake_proc, "4242", "cmdline"), "wb") as f:
            f.write(("%s/build/bxmw/bxtool_build\x00build\x00vision\x00" % self.ws).encode())
        return fake_proc

    def test_quick_builds_only_test_targets(self):
        log = self.write_fake_cmake()
        steps = bg.run_gate("demo_pkg", self.ws, quick=True, proc_root=None)
        self.assertEqual([s["name"] for s in steps], ["build-tests", "unit_test_demo", "py:tests"])
        self.assertTrue(all(s["returncode"] == 0 for s in steps))
        args = self.cmake_args(log)
        self.assertEqual(args[:2], ["--build", os.path.join(self.ws, "build", "demo_pkg")])
        self.assertEqual(args[-2:], ["--target", "unit_test_demo"])

    def test_quick_refuses_missing_build_tree(self):
        shutil.rmtree(os.path.join(self.ws, "build", "demo_pkg"))
        with self.assertRaises(RuntimeError):
            bg.run_gate("demo_pkg", self.ws, quick=True, proc_root=None)

    def test_quick_builds_all_and_warns_without_test_targets(self):
        log = self.write_fake_cmake(targets=())
        steps = bg.run_gate("demo_pkg", self.ws, quick=True, proc_root=None)
        self.assertEqual(steps[0]["name"], "build-all")
        self.assertNotIn("--target", self.cmake_args(log))
        self.assertTrue(steps[0]["output"][-1].startswith("WARN: no unit_test_* target"))

    def test_quick_builds_all_when_cmake_files_changed(self):
        log = self.write_fake_cmake()
        os.utime(os.path.join(self.ws, "build", "demo_pkg", "Makefile"), (1, 1))
        with open(os.path.join(self.repo, "CMakeLists.txt"), "w", encoding="utf-8") as f:
            f.write("add_executable(unit_test_new t.cpp)\n")
        steps = bg.run_gate("demo_pkg", self.ws, quick=True, proc_root=None)
        self.assertEqual(steps[0]["name"], "build-all")
        self.assertNotIn("--target", self.cmake_args(log))

    def test_quick_runs_target_added_by_cmake_change(self):
        log = self.write_fake_cmake()
        build_dir = os.path.join(self.ws, "build", "demo_pkg")
        new_exe = os.path.join(build_dir, "unit_test_new")
        write_exec(os.path.join(self.ws, "fake_cmake"),
                   '#!/bin/sh\necho "$@" > %s\n'
                   'echo "# Target rules for targets named unit_test_new" >> %s/Makefile\n'
                   'printf \'#!/bin/sh\\necho "[  PASSED  ] 2 tests."\\n\' > %s && chmod +x %s\n'
                   % (log, build_dir, new_exe, new_exe))
        os.utime(os.path.join(build_dir, "Makefile"), (1, 1))
        with open(os.path.join(self.repo, "CMakeLists.txt"), "w", encoding="utf-8") as f:
            f.write("add_executable(unit_test_new t.cpp)\n")
        steps = bg.run_gate("demo_pkg", self.ws, quick=True, proc_root=None)
        new_step = [s for s in steps if s["name"] == "unit_test_new"]
        self.assertEqual(len(new_step), 1)
        self.assertEqual(new_step[0]["output"], ["[  PASSED  ] 2 tests."])

    def test_quick_fails_when_built_binary_is_missing(self):
        self.write_fake_cmake(targets=("unit_test_gone",))
        steps = bg.run_gate("demo_pkg", self.ws, quick=True, proc_root=None)
        self.assertEqual(steps[-1]["name"], "unit_test_gone")
        self.assertEqual(steps[-1]["returncode"], 1)

    def test_quick_runs_newest_copy_from_subdir(self):
        self.write_fake_cmake()
        sub = os.path.join(self.ws, "build", "demo_pkg", "tests", "unit_test_demo")
        write_exec(sub, '#!/bin/sh\necho "[  PASSED  ] 1 test."\n')
        os.utime(os.path.join(self.ws, "build", "demo_pkg", "unit_test_demo"), (1, 1))
        steps = bg.run_gate("demo_pkg", self.ws, quick=True, proc_root=None)
        self.assertEqual(steps[1]["output"], ["[  PASSED  ] 1 test."])

    def test_quick_and_full_refuse_while_bxbuild_runs(self):
        self.write_fake_cmake()
        fake_proc = self.fake_proc_with_build()
        for quick in (True, False):
            with self.assertRaises(RuntimeError):
                bg.run_gate("demo_pkg", self.ws, quick=quick, proc_root=fake_proc)

    def test_full_gate_keeps_syntax_check_for_bxmw(self):
        os.makedirs(os.path.join(self.ws, "src", "bxmw"))
        steps = bg.run_gate("bxmw", self.ws, do_test=False, proc_root=None)
        self.assertEqual([s["name"] for s in steps], ["syntax", "build"])

    def test_no_build_warns_on_binary_older_than_sources(self):
        exe = os.path.join(self.ws, "build", "demo_pkg", "unit_test_demo")
        with open(os.path.join(self.repo, "node.cpp"), "w", encoding="utf-8") as f:
            f.write("int main() { return 0; }\n")
        os.utime(exe, (1, 1))
        steps = bg.run_gate("demo_pkg", self.ws, do_build=False, proc_root=None)
        test_step = [s for s in steps if s["name"] == "unit_test_demo"][0]
        self.assertTrue(test_step["output"][0].startswith("WARN: binary older"))

    def main_files(self):
        """Every file under the main workspace's build and src, with its content and time."""
        found = {}
        for top in ("build", "src"):
            for folder, _, names in os.walk(os.path.join(self.ws, top)):
                if ".git" in folder.split(os.sep):
                    continue
                for name in names:
                    path = os.path.join(folder, name)
                    with open(path, "rb") as f:
                        found[path] = (f.read(), os.stat(path).st_mtime_ns)
        return found

    def make_worktree(self):
        root = os.path.join(self.ws, "worktrees", "topic")
        os.makedirs(os.path.join(root, "src"))
        for name in ("bxmw", "bxschema"):
            os.makedirs(os.path.join(self.ws, "src", name), exist_ok=True)
        git(self.repo, "worktree", "add", "-b", "feat/topic", os.path.join(root, "src", "demo_pkg"))
        os.makedirs(os.path.join(root, "src", "demo_pkg", "config"))
        with open(os.path.join(root, "src", "demo_pkg", "config", "alpha.yaml"), "w", encoding="utf-8") as f:
            f.write("a: 1\n")
        write_exec(
            os.path.join(self.ws, "build", "bxmw", "compile_check_syntax"),
            '#!/bin/sh\n[ "$PWD" = "%s/src" ] || { echo "WRONG_CWD:$PWD"; exit 1; }\necho PASS\n' % root,
        )
        log = os.path.join(self.ws, "cmake_args.log")
        fake = os.path.join(self.ws, "fake_cmake")
        write_exec(fake, """#!/bin/sh
echo "$@" >> %s
[ "$1" = "-S" ] || exit 0
echo "CMAKE_COMMAND:INTERNAL=%s" > "$4/CMakeCache.txt"
echo "# Target rules for targets named unit_test_demo" > "$4/Makefile"
printf '#!/bin/sh\\n[ -f config/alpha.yaml ] && echo "[  PASSED  ] 3 tests."\\n' > "$4/unit_test_demo"
chmod +x "$4/unit_test_demo"
""" % (log, fake))
        with open(os.path.join(self.ws, "build", "demo_pkg", "CMakeCache.txt"), "w", encoding="utf-8") as f:
            f.write("CMAKE_COMMAND:INTERNAL=%s\n" % fake)
        return root, log

    def test_worktree_builds_in_its_own_folder_against_main_bxmw(self):
        root, log = self.make_worktree()
        before = self.main_files()
        steps = bg.run_gate("demo_pkg", self.ws, worktree=root, proc_root=None)
        self.assertEqual([s["name"] for s in steps], ["configure", "syntax", "build-all", "unit_test_demo", "py:tests"])
        self.assertTrue(all(s["returncode"] == 0 for s in steps), steps)
        self.assertEqual(steps[3]["output"], ["[  PASSED  ] 3 tests."])
        self.assertEqual(os.path.realpath(os.path.join(root, "build", "bxmw")), os.path.join(self.ws, "build", "bxmw"))
        self.assertFalse(os.path.islink(os.path.join(root, "build", "demo_pkg")))
        self.assertIn("-B " + os.path.join(root, "build", "demo_pkg"), " ".join(self.cmake_args(log)))
        self.assertEqual(self.main_files(), before)

    def test_worktree_second_package_leaves_the_main_build_alone(self):
        root, _ = self.make_worktree()
        shutil.copytree(self.repo, os.path.join(self.ws, "src", "other_pkg"))
        main_build = os.path.join(self.ws, "build", "other_pkg")
        shutil.copytree(os.path.join(self.ws, "build", "demo_pkg"), main_build)
        os.makedirs(os.path.join(main_build, "config"))
        for name in ("Makefile", "config/alpha.yaml"):
            with open(os.path.join(main_build, name), "w", encoding="utf-8") as f:
                f.write("main\n")
        other = os.path.join(root, "src", "other_pkg")
        git(os.path.join(self.ws, "src", "other_pkg"), "worktree", "prune")
        git(os.path.join(self.ws, "src", "other_pkg"), "worktree", "add", "-b", "feat/other", other)
        os.makedirs(os.path.join(other, "config"))
        with open(os.path.join(other, "config", "alpha.yaml"), "w", encoding="utf-8") as f:
            f.write("mine\n")
        before = self.main_files()
        bg.run_gate("demo_pkg", self.ws, worktree=root, proc_root=None)
        steps = bg.run_gate("other_pkg", self.ws, worktree=root, proc_root=None)
        self.assertEqual([s["name"] for s in steps][:3], ["configure", "syntax", "build-all"])
        self.assertTrue(all(s["returncode"] == 0 for s in steps), steps)
        self.assertEqual(self.main_files(), before)

    def test_worktree_refuses_a_build_folder_linked_to_the_main_one(self):
        root, _ = self.make_worktree()
        os.makedirs(os.path.join(root, "build"))
        os.symlink(os.path.join(self.ws, "build", "demo_pkg"), os.path.join(root, "build", "demo_pkg"))
        before = self.main_files()
        with self.assertRaises(RuntimeError):
            bg.run_gate("demo_pkg", self.ws, worktree=root, proc_root=None)
        self.assertEqual(self.main_files(), before)

    def test_workspace_is_found_from_inside_a_task_folder(self):
        root, _ = self.make_worktree()
        bg.run_gate("demo_pkg", self.ws, worktree=root, proc_root=None)
        for folder in (os.path.join(root, "src", "demo_pkg"), os.path.join(root, "build", "demo_pkg")):
            self.assertEqual(bg.resolve_workspace(None, cwd=folder), self.ws)

    def test_worktree_formats_its_own_copy(self):
        root, _ = self.make_worktree()
        # Picks its root like the real tool: the working folder if it has src/, then BX_SOURCE_DIR, then the parent.
        write_exec(
            os.path.join(self.ws, "build", "bxmw", "compile_check_syntax"),
            '#!/bin/sh\n'
            'if [ -d src ]; then R=$PWD; elif [ -n "$BX_SOURCE_DIR" ]; then R=$BX_SOURCE_DIR; else R=$(dirname "$PWD"); fi\n'
            '[ "$1" = "--clangformat" ] && echo formatted > "$R/src/$2/formatted.h"\necho PASS\n',
        )
        with open(os.path.join(self.ws, "build", "setup.sh"), "a", encoding="utf-8") as f:
            f.write('alias bxclangformat="%s/build/bxmw/compile_check_syntax --clangformat"\n' % self.ws)
        before = self.main_files()
        steps = bg.run_gate("demo_pkg", self.ws, worktree=root, do_format=True, proc_root=None)
        self.assertEqual([s["name"] for s in steps][:3], ["configure", "format", "syntax"])
        self.assertTrue(os.path.isfile(os.path.join(root, "src", "demo_pkg", "formatted.h")))
        self.assertEqual(self.main_files(), before)

    def test_worktree_quick_reuses_configuration_and_refreshes_config(self):
        root, log = self.make_worktree()
        bg.run_gate("demo_pkg", self.ws, worktree=root, proc_root=None)
        with open(os.path.join(root, "src", "demo_pkg", "config", "alpha.yaml"), "w", encoding="utf-8") as f:
            f.write("a: 2\n")
        steps = bg.run_gate("demo_pkg", self.ws, worktree=root, quick=True, proc_root=None)
        self.assertEqual([s["name"] for s in steps], ["build-tests", "unit_test_demo", "py:tests"])
        with open(os.path.join(root, "build", "demo_pkg", "config", "alpha.yaml"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "a: 2\n")

    def test_worktree_refuses_its_own_copy_of_bxmw(self):
        root, _ = self.make_worktree()
        os.makedirs(os.path.join(root, "src", "bxmw"))
        with self.assertRaises(RuntimeError):
            bg.run_gate("demo_pkg", self.ws, worktree=root, proc_root=None)

    def test_worktree_refuses_bxmw_after_another_package_linked_it(self):
        root, _ = self.make_worktree()
        bg.run_gate("demo_pkg", self.ws, worktree=root, proc_root=None)
        before = self.main_files()
        with self.assertRaises(RuntimeError):
            bg.run_gate("bxmw", self.ws, worktree=root, proc_root=None)
        self.assertEqual(self.main_files(), before)

    def test_extra_test_command_failure_fails_the_run(self):
        steps = bg.run_gate("demo_pkg", self.ws, do_build=False, extra_test_cmds=["echo bad; exit 3"], proc_root=None)
        self.assertEqual((steps[-1]["name"], steps[-1]["returncode"], steps[-1]["output"]), ("cmd:echo", 3, ["bad"]))

    def test_extracts_compiler_and_gtest_failures(self):
        err_out = "Building foo.cpp\n/path/foo.cpp:42:5: error: 'x' was not declared\nBuilding bar.cpp\n"
        self.assertEqual(bg.summarize_build_output(err_out, 1), ["/path/foo.cpp:42:5: error: 'x' was not declared"])
        gt_out = (
            "[ RUN      ] A.One\n"
            "/path/test.cpp:10: Failure\n"
            "Expected: 1\n"
            "Actual: 2\n"
            "[  FAILED  ] A.One (1 ms)\n"
        )
        summary = bg.summarize_gtest_output(gt_out, 1)
        self.assertIn("[  FAILED  ] A.One (1 ms)", summary)
        self.assertIn("Expected: 1", summary)

    def test_detects_concurrent_bxtool_build(self):
        fake_proc = tempfile.mkdtemp(prefix="fake_proc_")
        try:
            os.makedirs(os.path.join(fake_proc, "99999"))
            with open(os.path.join(fake_proc, "99999", "cmdline"), "wb") as f:
                f.write(b"/mnt/hdd/zmq_ws/build/bxmw/bxtool_build\x00build\x00vision\x00")
            os.makedirs(os.path.join(fake_proc, "99998"))
            with open(os.path.join(fake_proc, "99998", "cmdline"), "wb") as f:
                f.write(b"/bin/bash\x00-c\x00while pgrep -f bxtool_build; do sleep 1; done\x00")
            found = bg.find_running_bxbuilds(proc_root=fake_proc, self_pid=1, ws="/mnt/hdd/zmq_ws")
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0][0], 99999)
            self.assertEqual(bg.find_running_bxbuilds(proc_root=fake_proc, self_pid=1, ws="/tmp/other_ws"), [])
        finally:
            shutil.rmtree(fake_proc, ignore_errors=True)

    def test_bx_env_prepends_local_bin_and_clears_stale_bx_vars(self):
        env = bg.bx_env({"HOME": "/home/u", "PATH": "/pyenv/bin:/usr/local/bin", "BX_SOURCE_DIR": "/old", "BX_PREFIX_PATH": "/old/build"})
        self.assertTrue(env["PATH"].startswith("/home/u/.local/bin:/usr/bin:"))
        self.assertNotIn("BX_SOURCE_DIR", env)
        self.assertNotIn("BX_PREFIX_PATH", env)


if __name__ == "__main__":
    unittest.main()
