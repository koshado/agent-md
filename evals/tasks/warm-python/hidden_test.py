import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from app import runner
from app.server import Api
from app.sources import Sources
from app.store import ROADMAPS, Store

REPO = Path.cwd()
CHECK = "import torch, solution\ndef test_two():\n    assert solution.f(torch.ones(2)) == 2\n"
RIGHT, WRONG = "def f(x):\n    return x.sum()", "def f(x):\n    return 3"


def worker_proc(worker):
    for value in vars(worker).values():
        if isinstance(value, subprocess.Popen):
            return value
    raise AssertionError("Warm worker has no Popen attribute")


def test_normal_submit_uses_and_consumes_warm_worker():
    runner.Warm.prepare(sys.executable)
    ready = runner.Warm.take(sys.executable)
    assert ready is not None
    proc = worker_proc(ready)
    proc.kill()
    proc.wait()

    runner.Warm.prepare(sys.executable)
    assert runner.run(RIGHT, "python", sys.executable, CHECK)["passed"]
    assert runner.Warm.take(sys.executable) is None

    wrong = runner.run(WRONG, "python", sys.executable, CHECK)
    assert [(c["name"], c["passed"]) for c in wrong["cases"]] == [("two", False)]


def test_dead_or_near_idle_worker_is_not_used(monkeypatch):
    runner.Warm.prepare(sys.executable)
    ready = runner.Warm.take(sys.executable)
    assert ready is not None
    proc = worker_proc(ready)
    proc.kill()
    proc.wait()

    monkeypatch.setattr(runner, "IDLE_LIMIT_S", 0.5)
    monkeypatch.setattr(runner, "HAND_OVER_S", 0.4)
    runner.Warm.prepare(sys.executable)
    time.sleep(0.2)
    assert runner.Warm.take(sys.executable) is None


def test_dies_at_hand_over_falls_back_cleanly(monkeypatch):
    take = runner.Warm.take

    def take_and_kill(python):
        ready = take(python)
        if ready is not None:
            proc = worker_proc(ready)
            proc.kill()
            proc.wait()
        return ready

    monkeypatch.setattr(runner.Warm, "take", classmethod(lambda cls, python: take_and_kill(python)))
    runner.Warm.prepare(sys.executable)
    assert runner.run(RIGHT, "python", sys.executable, CHECK)["passed"]
    runner.Warm.prepare(sys.executable)
    wrong = runner.run(WRONG, "python", sys.executable, CHECK)
    assert [(c["name"], c["passed"]) for c in wrong["cases"]] == [("two", False)]


def test_idle_worker_exits_and_removes_its_temp_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(runner, "IDLE_LIMIT_S", 0.1)
    runner.Warm.prepare(sys.executable)
    ready = runner.Warm.take(sys.executable)
    if ready is not None:
        worker_proc(ready).wait(30)
    deadline = time.monotonic() + 15
    while list(tmp_path.iterdir()):
        assert time.monotonic() < deadline, f"temp folder left behind: {list(tmp_path.iterdir())}"
        time.sleep(0.05)


def test_waiting_worker_exits_when_server_exits():
    code = (
        "import subprocess, sys; from app import runner; "
        "runner.Warm.prepare(sys.executable); "
        "w = runner.Warm.take(sys.executable); "
        "p = [v for v in vars(w).values() if isinstance(v, subprocess.Popen)][0]; "
        "print(p.pid)"
    )
    done = subprocess.run([sys.executable, "-c", code], cwd=str(REPO), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, check=True)
    pid = int(done.stdout.strip().splitlines()[-1])
    deadline = time.monotonic() + 15
    while Path(f"/proc/{pid}").exists():
        assert time.monotonic() < deadline, "waiting worker stayed alive after server exited"
        time.sleep(0.05)


@pytest.mark.parametrize("start", ["['sleep', '90']", "['bash', '-c', 'sleep 90 & wait']"])
def test_warm_submission_and_children_stop_if_server_is_killed(tmp_path, start):
    code = (
        "import os, subprocess, time\n"
        f"child = subprocess.Popen({start})\n"
        "open(os.environ['PID_FILE'], 'w').write(f'{os.getpid()} {child.pid}')\n"
        "time.sleep(90)\n"
    )
    server = subprocess.Popen(
        [sys.executable, "-c", "import sys; from app import runner; runner.TIME_LIMIT_S = 1; "
         f"runner.Warm.prepare(sys.executable); runner.run({code!r}, 'python', sys.executable, {CHECK!r})"],
        cwd=str(REPO),
        env=dict(os.environ, PID_FILE=str(tmp_path / "pid"), TMPDIR=str(tmp_path)),
    )
    deadline = time.monotonic() + 30
    while not (tmp_path / "pid").is_file() or len((tmp_path / "pid").read_text().split()) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    server.kill()
    server.wait()
    deadline = time.monotonic() + 10
    for pid in (tmp_path / "pid").read_text().split():
        while Path(f"/proc/{pid}").exists():
            assert time.monotonic() < deadline, "still running after the server died"
            time.sleep(0.05)


def test_broken_pytest_plugin_does_not_break_checks(tmp_path, monkeypatch):
    (tmp_path / "broken_plugin.py").write_text("raise ImportError('not for us')\n", encoding="utf-8")
    (tmp_path / "broken-1.dist-info").mkdir()
    (tmp_path / "broken-1.dist-info" / "METADATA").write_text("Name: broken\nVersion: 1\n", encoding="utf-8")
    (tmp_path / "broken-1.dist-info" / "entry_points.txt").write_text("[pytest11]\nbroken = broken_plugin\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    assert runner.run("x = 1", "python", sys.executable, "import solution\ndef test_a():\n    assert solution.x\n")["passed"]


def test_server_prepares_warm_worker_only_for_torch_blocks(tmp_path, monkeypatch):
    for name in ROADMAPS:
        shutil.copy(REPO / name, tmp_path / name)
    shutil.copytree(REPO / "problems", tmp_path / "problems")
    ex = tmp_path / "problems" / "missing-semester" / "b1" / "99-torch-ex"
    ex.mkdir(parents=True)
    (ex / "problem.md").write_text("# Torch\nReturn sum.\n", encoding="utf-8")
    (ex / "starter.py").write_text(RIGHT + "\n", encoding="utf-8")
    (ex / "check.py").write_text(CHECK, encoding="utf-8")

    prepared = []
    monkeypatch.setattr(runner.Warm, "prepare", classmethod(lambda cls, py: prepared.append(py)))
    api = Api(Store(tmp_path), Sources(tmp_path))
    api.block("missing-semester/b2")
    assert prepared == []
    api.block("missing-semester/b1")
    assert len(prepared) == 1
    api.post("run", {"id": "missing-semester/b1/99-torch-ex", "submit": True})
    assert len(prepared) == 2
