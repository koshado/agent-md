import shutil
import sys
from pathlib import Path

import pytest

from app import roadmap, runner
from app.server import Api
from app.sources import Sources
from app.store import ROADMAPS, Store

REPO = Path.cwd()
CPP_CHECK = (
    '#include <gtest/gtest.h>\n'
    '#include "solution.cpp"\n'
    'TEST(Add, Two) { EXPECT_EQ(add(1, 2), 3); }\n'
    'TEST(Add, Zero) { EXPECT_EQ(add(0, 0), 0); }\n'
)


@pytest.fixture
def copy_root(tmp_path):
    for name in ROADMAPS:
        shutil.copy(REPO / name, tmp_path / name)
    shutil.copytree(REPO / "problems", tmp_path / "problems")
    return tmp_path


def test_study_order_parses_stages_and_reaches_every_gate():
    store = Store(REPO)
    stages = store.stages()
    listed = [block.id for _, pairs in stages for _, block in pairs]
    assert len(listed) > 20 and len(set(listed)) == len(listed)
    assert [i for i in listed if "/part-" in i] == [
        "sonar-segmentation/part-a",
        "3d-vision-dlt/part-b",
        "ros-pipeline-tracking/part-c",
    ]
    assert [title.split(":")[0] for title, _ in stages] == [f"Stage {n}" for n in range(1, len(stages) + 1)]


def test_wrong_study_order_id_names_id_and_roadmap(copy_root):
    path = copy_root / ROADMAPS[0]
    path.write_text(path.read_text(encoding="utf-8").replace("`3b1b/b1`", "`3b1b/b999`"), encoding="utf-8")
    store = Store(copy_root)
    with pytest.raises(KeyError) as info:
        store.next_block()
    msg = str(info.value)
    assert "3b1b/b999" in msg and ROADMAPS[0] in msg


def test_next_block_and_api_follow_study_order(copy_root):
    store = Store(copy_root)
    order = list(store.path())
    assert order[0].split("/")[0] != order[1].split("/")[0]
    store.tick(order[0], True)
    assert store.next_block()[1].id == order[1]

    api = Api(store, Sources(copy_root))
    home = api.home()
    assert "stages" in home and len(home["stages"]) == len(store.stages())
    assert home["stages"][0]["blocks"][0]["id"] == order[0]
    assert home["next"]["id"] == order[1] and home["next"]["stage"] == store.path()[order[1]]

    in_path = api.block(order[1])
    assert in_path["stage"] == store.path()[order[1]]
    assert in_path["order"] == order
    assert in_path["course"]["optional"] is False

    optional = [b.id for _, s in store.sections() for c in s.courses for b in c.blocks if b.id not in store.path()]
    assert optional
    opt_block = api.block(optional[0])
    assert opt_block["stage"] is None
    assert opt_block["order"] != order


def test_cpp_checks_pass_fail_and_keep_suite_names():
    good = runner.run("int add(int a, int b) { return a + b; }", "cpp", sys.executable, CPP_CHECK)
    assert good["passed"] and [c["name"] for c in good["cases"]] == ["Add.Two", "Add.Zero"]
    bad = runner.run("int add(int a, int b) { return a - b; }", "cpp", sys.executable, CPP_CHECK)
    assert not bad["passed"]
    assert [c["passed"] for c in bad["cases"]] == [False, True]
    assert "Which is: -1" in bad["cases"][0]["message"]


@pytest.mark.parametrize("body, shown", [
    ("return a + b", "error: expected"),
    ("int unused; return a + b;", "unused variable"),
    ("int* p = new int[1]; int c = p[a]; delete[] p; return c * 0 + a + b;", "heap-buffer-overflow"),
    ("int big = 2147483647; big += a; return big * 0 + a + b;", "signed integer overflow"),
])
def test_broken_cpp_fails_and_shows_diagnostic(body, shown):
    result = runner.run(f"int add(int a, int b) {{ {body} }}", "cpp", sys.executable, CPP_CHECK)
    assert not result["passed"] and shown in result["output"]


def test_cpp_leak_fails_although_every_gtest_passes():
    result = runner.run("int add(int a, int b) { int* sum = new int(a + b); return *sum; }", "cpp", sys.executable, CPP_CHECK)
    assert [c["passed"] for c in result["cases"]] == [True, True]
    assert not result["passed"] and "detected memory leaks" in result["output"]


def test_cpp_check_can_request_thread_sanitizer():
    race = (
        "#include <thread>\n"
        "int add(int a, int b) { int sum = 0; std::thread t([&] { sum = a; }); int seen = sum; t.join(); "
        "return seen * 0 + sum + b; }"
    )
    result = runner.run(race, "cpp", sys.executable, "// build: -fsanitize=thread\n" + CPP_CHECK)
    assert not result["passed"] and "data race" in result["output"]


def test_cpp_standalone_and_eigen_headers():
    standalone = '#include <iostream>\n#ifndef CHECK\nint main() { std::cout << "ok-cpp"; }\n#endif\n'
    res = runner.run(standalone, "cpp", sys.executable)
    assert res["passed"] and res["output"] == "ok-cpp"

    eigen_sol = "#include <Eigen/Dense>\ndouble norm2(double x, double y) { return Eigen::Vector2d(x, y).squaredNorm(); }\n"
    eigen_chk = '#include <gtest/gtest.h>\n#include "solution.cpp"\nTEST(Vec, Norm) { EXPECT_DOUBLE_EQ(norm2(3, 4), 25.0); }\n'
    res = runner.run(eigen_sol, "cpp", sys.executable, eigen_chk)
    assert res["passed"] and [c["name"] for c in res["cases"]] == ["Vec.Norm"]


def test_store_discovers_cpp_exercise_and_scratch(copy_root):
    ex = copy_root / "problems" / "missing-semester" / "b1" / "09-cpp-add"
    ex.mkdir(parents=True)
    (ex / "problem.md").write_text("# Add two numbers\nWrite add.\n", encoding="utf-8")
    (ex / "starter.cpp").write_text("int add(int a, int b) { return 0; }\n", encoding="utf-8")
    (ex / "check.cpp").write_text(CPP_CHECK, encoding="utf-8")
    store = Store(copy_root)
    course, block = store.block("missing-semester/b1")
    cpp_ex = [e for e in store.exercises(course, block) if e.language == "cpp"]
    assert len(cpp_ex) == 1 and cpp_ex[0].check == ex / "check.cpp"
    scratch = store.exercise("missing-semester/b1/cpp")
    assert scratch.language == "cpp" and scratch.solution.suffix == ".cpp"
