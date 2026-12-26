import ast
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, "shared/scripts")
import bx_gate as bg


def write_exec(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def snapshot(ws: Path) -> dict:
    found = {}
    for top in ("build", "src"):
        for folder, _, names in os.walk(str(ws / top)):
            if ".git" in folder.split(os.sep):
                continue
            for name in names:
                p = Path(folder) / name
                found[str(p)] = (p.read_bytes(), p.stat().st_mtime_ns)
    return found


@pytest.fixture
def env(tmp_path):
    ws = tmp_path / "zmq_ws"
    for pkg in ("demo_pkg", "other_pkg"):
        repo = ws / "src" / pkg
        (repo / "tests").mkdir(parents=True)
        (ws / "build" / pkg).mkdir(parents=True)
        (repo / "helper.py").write_text("x = 1\n", encoding="utf-8")
        (repo / "tests" / "test_h.py").write_text(
            "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): self.assertEqual(1, 1)\n",
            encoding="utf-8",
        )
        git(repo, "init", "-b", "main")
        git(repo, "config", "user.email", "t@example.com")
        git(repo, "config", "user.name", "T")
        git(repo, "add", ".")
        git(repo, "commit", "-m", "chore: init")
    for shared in ("bxmw", "bxschema"):
        (ws / "src" / shared).mkdir(parents=True, exist_ok=True)
    (ws / "build" / "bxmw").mkdir(parents=True, exist_ok=True)
    (ws / "build" / "setup.sh").write_text(
        'export BX_SOURCE_DIR="%s"\n'
        'export BX_PREFIX_PATH="%s/build"\n'
        'alias bxbuild="%s/build/bxmw/fake_build"\n'
        'alias bxclangformat="%s/build/bxmw/compile_check_syntax --clangformat"\n' % (ws, ws, ws, ws),
        encoding="utf-8",
    )
    write_exec(ws / "build" / "bxmw" / "fake_build", "#!/bin/sh\necho ok\n")
    write_exec(
        ws / "build" / "bxmw" / "compile_check_syntax",
        '#!/bin/sh\n'
        'if [ -d src ]; then R=$PWD; elif [ -n "$BX_SOURCE_DIR" ]; then R=$BX_SOURCE_DIR; else R=$(dirname "$PWD"); fi\n'
        'if [ "$1" = "--clangformat" ]; then echo formatted > "$R/src/$2/formatted.h"; fi\n'
        'echo PASS\n',
    )
    log = tmp_path / "cmake.log"
    fake = tmp_path / "fake_cmake"
    write_exec(
        fake,
        '#!/bin/sh\n'
        'echo "$@" >> "%s"\n'
        '[ "$1" = "-S" ] || exit 0\n'
        'echo "CMAKE_COMMAND:INTERNAL=%s" > "$4/CMakeCache.txt"\n'
        'echo "# Target rules for targets named unit_test_ok" > "$4/Makefile"\n'
        'printf \'#!/bin/sh\\necho "[  PASSED  ] 1 test."\\n\' > "$4/unit_test_ok"\n'
        'chmod +x "$4/unit_test_ok"\n' % (log, fake),
    )
    for pkg in ("demo_pkg", "other_pkg"):
        (ws / "build" / pkg / "CMakeCache.txt").write_text("CMAKE_COMMAND:INTERNAL=%s\n" % fake, encoding="utf-8")
    root = ws / "worktrees" / "topic"
    (root / "src").mkdir(parents=True)
    git(ws / "src" / "demo_pkg", "worktree", "add", "-b", "feat/t", str(root / "src" / "demo_pkg"))
    return ws, root, log


def test_python_38_syntax():
    ast.parse(Path("shared/scripts/bx_gate.py").read_text(encoding="utf-8"), feature_version=(3, 8))


def test_second_package_in_same_worktree_leaves_main_build_alone(env):
    ws, root, log = env
    (ws / "build" / "other_pkg" / "sentinel.txt").write_text("main\n", encoding="utf-8")
    git(ws / "src" / "other_pkg", "worktree", "add", "-b", "feat/t", str(root / "src" / "other_pkg"))
    before = snapshot(ws)
    for pkg in ("demo_pkg", "other_pkg"):
        steps = bg.run_gate(pkg, str(ws), worktree=str(root), proc_root=None)
        assert all(s["returncode"] == 0 for s in steps), steps
        assert not (root / "build" / pkg).is_symlink()
    assert snapshot(ws) == before
    lines = log.read_text(encoding="utf-8").splitlines()
    other_cfg = [l for l in lines if "-S " + str(root / "src" / "other_pkg") in l][0]
    assert str(ws / "build" / "demo_pkg") in other_cfg
    assert str(ws / "build" / "other_pkg") not in other_cfg.split("-DCMAKE_PREFIX_PATH=")[1].split()[0]


def test_refuses_symlinked_build_or_source_folder(env):
    ws, root, _ = env
    (root / "build").mkdir(parents=True, exist_ok=True)
    os.symlink(str(ws / "build" / "demo_pkg"), str(root / "build" / "demo_pkg"))
    before = snapshot(ws)
    with pytest.raises(RuntimeError):
        bg.run_gate("demo_pkg", str(ws), worktree=str(root), proc_root=None)
    assert snapshot(ws) == before

    (root / "build" / "demo_pkg").unlink()
    git(ws / "src" / "demo_pkg", "worktree", "remove", "--force", str(root / "src" / "demo_pkg"))
    os.symlink(str(ws / "src" / "demo_pkg"), str(root / "src" / "demo_pkg"))
    with pytest.raises(RuntimeError):
        bg.run_gate("demo_pkg", str(ws), worktree=str(root), proc_root=None)
    assert snapshot(ws) == before


@pytest.mark.parametrize("shared", ["bxmw", "bxschema"])
def test_refuses_shared_packages_even_after_linking(env, shared):
    ws, root, _ = env
    bg.run_gate("demo_pkg", str(ws), worktree=str(root), proc_root=None)
    before = snapshot(ws)
    with pytest.raises(RuntimeError):
        bg.run_gate(shared, str(ws), worktree=str(root), proc_root=None)
    assert snapshot(ws) == before


def test_resolve_workspace_finds_main_from_inside_task_folder(env):
    ws, root, _ = env
    bg.run_gate("demo_pkg", str(ws), worktree=str(root), proc_root=None)
    for folder in (root / "src" / "demo_pkg", root / "build" / "demo_pkg"):
        assert bg.resolve_workspace(None, cwd=str(folder)) == str(ws)


def test_worktree_format_edits_only_worktree_copy(env):
    ws, root, _ = env
    before = snapshot(ws)
    steps = bg.run_gate("demo_pkg", str(ws), worktree=str(root), do_format=True, proc_root=None)
    assert all(s["returncode"] == 0 for s in steps), steps
    assert (root / "src" / "demo_pkg" / "formatted.h").is_file()
    assert not (ws / "src" / "demo_pkg" / "formatted.h").exists()
    assert snapshot(ws) == before


def test_cli_rejects_main_workspace_as_worktree(env, tmp_path):
    ws, _, _ = env
    link = tmp_path / "ws_link"
    os.symlink(str(ws), str(link))
    for target in (ws, link):
        proc = subprocess.run(
            [sys.executable, "shared/scripts/bx_gate.py", "demo_pkg", "--ws", str(ws), "--worktree", str(target)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )
        assert proc.returncode == 2
