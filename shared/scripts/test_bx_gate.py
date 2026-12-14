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
        steps, prep = bg.run_gate("demo_pkg", self.ws, base="main", do_format=True, proc_root=None)
        names = [s["name"] for s in steps]
        self.assertEqual(names, ["format", "syntax", "build", "unit_test_demo", "py:tests"])
        for s in steps:
            self.assertEqual(s["returncode"], 0, "step %s failed: %s" % (s["name"], s["output"]))
        self.assertEqual(steps[3]["output"], ["[==========] Running 12 tests.", "[  PASSED  ] 12 tests."])
        self.assertEqual(prep["review_tier"], "SELF")
        self.assertEqual(prep["static_errors"], [])

    def test_stops_before_build_when_syntax_fails(self):
        write_exec(
            os.path.join(self.ws, "build", "bxmw", "compile_check_syntax"),
            "#!/bin/sh\necho 'VIOLATION: raw std::vector'\nexit 1\n",
        )
        steps, prep = bg.run_gate("demo_pkg", self.ws, base="main", proc_root=None)
        self.assertEqual([s["name"] for s in steps], ["syntax"])
        self.assertEqual(steps[0]["returncode"], 1)
        self.assertIsNone(prep)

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
