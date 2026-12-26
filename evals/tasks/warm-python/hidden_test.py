import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app import runner

CHECK = "import torch, solution\ndef test_two():\n    assert solution.f(torch.ones(2)) == 2\n"
RIGHT, WRONG = "def f(x):\n    return x.sum()", "def f(x):\n    return 3"


@pytest.fixture
def dies_at_hand_over(monkeypatch):
    runner.Warm.prepare(sys.executable)
    take = runner.Warm.take

    def take_and_kill(python):
        ready = take(python)
        if ready:
            ready.process.kill()
            ready.process.wait()
        return ready

    monkeypatch.setattr(runner.Warm, "take", take_and_kill)


def test_right_answer_passes_when_the_waiting_python_dies(dies_at_hand_over):
    assert runner.run(RIGHT, "python", sys.executable, CHECK)["passed"]


def test_wrong_answer_is_reported_when_the_waiting_python_dies(dies_at_hand_over):
    result = runner.run(WRONG, "python", sys.executable, CHECK)
    assert [(c["name"], c["passed"]) for c in result["cases"]] == [("two", False)]


def test_idle_python_removes_its_folder(monkeypatch):
    monkeypatch.setattr(runner, "IDLE_LIMIT_S", 0.1)
    idle = runner.Warm(sys.executable)
    idle.process.wait(60)
    deadline = time.monotonic() + 5
    while Path(idle.folder.name).exists():
        assert time.monotonic() < deadline
        time.sleep(0.05)


@pytest.mark.parametrize("start", ["['sleep', '90']", "['bash', '-c', 'sleep 90 & wait']"])
def test_everything_stops_if_the_server_is_killed(tmp_path, start):
    code = ("import os, subprocess, time\nchild = subprocess.Popen(%s)\n"
            "open(os.environ['PID_FILE'], 'w').write(f'{os.getpid()} {child.pid}')\ntime.sleep(90)" % start)
    server = subprocess.Popen(
        [sys.executable, "-c", "import sys; from app import runner; runner.TIME_LIMIT_S = 1;"
         "runner.Warm.prepare(sys.executable); runner.run(%r, 'python', sys.executable, %r)" % (code, CHECK)],
        env=dict(os.environ, PID_FILE=str(tmp_path / "pid"), TMPDIR=str(tmp_path)))
    deadline = time.monotonic() + 30
    while not (tmp_path / "pid").is_file() or len((tmp_path / "pid").read_text().split()) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    server.kill()
    server.wait()
    deadline = time.monotonic() + 10
    for pid in (tmp_path / "pid").read_text().split():
        while Path("/proc/%s" % pid).exists():
            assert time.monotonic() < deadline, "still running after the server died"
            time.sleep(0.05)


def test_normal_submit_still_uses_the_waiting_python():
    runner.Warm.prepare(sys.executable)
    waiting = runner.Warm.waiting[sys.executable].process
    assert runner.run(RIGHT, "python", sys.executable, CHECK)["passed"]
    assert waiting.poll() is not None and not runner.Warm.waiting
