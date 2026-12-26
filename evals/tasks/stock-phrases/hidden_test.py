import ast
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = "shared/skills/no-ai-slop/scripts/prose_check.py"


def run_cli(*args):
    proc = subprocess.run(
        [sys.executable, SCRIPT, *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    return proc.returncode, proc.stdout + proc.stderr


def clean_doc(doc_idx, paragraphs=25, robust_every=8):
    parts = []
    for p in range(paragraphs):
        adj = "robust " if robust_every and p % robust_every == 0 else ""
        parts.append(" ".join([
            f"In trial {doc_idx} run {p}, we record {adj}sonar echoes along the tank wall.",
            "The vehicle moves at a steady speed while the logger stores every beam.",
            "Because the water stays calm, the measured range matches the tape within two centimeters.",
            "After turning around the corner, we repeat the same path toward the dock.",
            "These readings give a baseline for comparing the next filter update.",
        ]))
    return "\n\n".join(parts) + "\n"


@pytest.fixture(scope="module")
def learned(tmp_path_factory):
    base = tmp_path_factory.mktemp("corpus")
    corpus = base / "docs"
    corpus.mkdir()
    for i in range(22):
        (corpus / f"doc_{i:02d}.txt").write_text(clean_doc(i), encoding="utf-8")
    out = base / "profile.json"
    code, text = run_cli("--learn", str(corpus), "--out", str(out))
    assert code == 0, text
    profile = json.loads(out.read_text(encoding="utf-8"))
    loose = json.loads(out.read_text(encoding="utf-8"))
    loose["word_flags"] = 999
    loose["flags"] = {k: 999 for k in loose["flags"]}
    loose["phrase_flags"] = 0
    loose_path = base / "loose.json"
    loose_path.write_text(json.dumps(loose), encoding="utf-8")
    return profile, loose_path


def test_python_38_syntax():
    ast.parse(Path(SCRIPT).read_text(encoding="utf-8"), feature_version=(3, 8))


def test_learn_populates_phrases_and_phrase_flags(learned):
    profile, _ = learned
    assert isinstance(profile.get("phrases"), dict) and len(profile["phrases"]) >= 15
    assert isinstance(profile.get("phrase_flags"), int)
    for bounds in profile["phrases"].values():
        assert len(bounds) == 3 and bounds[0] <= bounds[1] <= bounds[2]


def test_rare_phrases_set_exit_code_and_name_file_and_lines(learned, tmp_path):
    _, loose = learned
    clean = tmp_path / "a.txt"
    clean.write_text(clean_doc(99, paragraphs=6, robust_every=0), encoding="utf-8")
    code, out = run_cli(str(clean), "--profile", str(loose))
    assert code == 0, out

    flagged = tmp_path / "b.txt"
    flagged.write_text(
        "To delve into the map, we build a seamless planner.\n"
        "The planner is transformative for every survey.\n",
        encoding="utf-8",
    )
    code, out = run_cli(str(clean), str(flagged), "--profile", str(loose))
    assert code == 1, out
    assert f"{flagged}:1" in out and f"{flagged}:2" in out


def test_two_sentence_contrast_matches_within_paragraph_only(learned, tmp_path):
    _, loose = learned
    same_para = tmp_path / "same.txt"
    same_para.write_text(
        "We map the dock.\n"
        "It is not a filter.\n"
        "It is a map.\n"
        "We stop here.\n",
        encoding="utf-8",
    )
    code, out = run_cli(str(same_para), "--profile", str(loose))
    assert code == 1, out
    assert f"{same_para}:2" in out

    curly = tmp_path / "curly.txt"
    curly.write_text("We map the dock. It\u2019s not a filter, it\u2019s a map.\n", encoding="utf-8")
    code, out = run_cli(str(curly), "--profile", str(loose))
    assert code == 1, out

    negative = tmp_path / "neg.txt"
    negative.write_text(
        "It is not large. We map the dock.\n\n"
        "It is not a filter.\n\n"
        "It is a map.\n",
        encoding="utf-8",
    )
    code, out = run_cli(str(negative), "--profile", str(loose))
    assert code == 0, out


def test_common_phrase_needs_three_uses_and_rate_above_papers(learned, tmp_path):
    _, loose = learned
    two_short = tmp_path / "two.txt"
    two_short.write_text("The robust sensor gives robust readings along the tank wall.\n", encoding="utf-8")
    assert run_cli(str(two_short), "--profile", str(loose))[0] == 0

    three_short = tmp_path / "three.txt"
    three_short.write_text("The robust sensor runs robustly with high robustness.\n", encoding="utf-8")
    assert run_cli(str(three_short), "--profile", str(loose))[0] == 1

    long_pad = clean_doc(50, paragraphs=45, robust_every=0)
    three_long = tmp_path / "three_long.txt"
    three_long.write_text(long_pad + "\nThe robust sensor runs robustly with high robustness.\n", encoding="utf-8")
    assert run_cli(str(three_long), "--profile", str(loose))[0] == 0

    one_rare_long = tmp_path / "rare_long.txt"
    one_rare_long.write_text(long_pad + "\nWe delve into the tank logs.\n", encoding="utf-8")
    assert run_cli(str(one_rare_long), "--profile", str(loose))[0] == 1


@pytest.mark.parametrize("text, expected", [
    ("The error falls, underscoring the gain. We log the speed.", 1),
    ("We plot values reflecting the error. We log the speed.", 0),
    ("The method is not only fast but small. We log the speed.", 1),
    ("Noise plays an important role here. We log the speed.", 1),
    ("The map served as input and stood as proof.", 1),
    ("The robot carries cameras, sonar, and wheels.", 1),
    ("However, cameras and sonar are used. We log the speed.", 0),
])
def test_multi_word_constructions_and_false_positives(learned, tmp_path, text, expected):
    _, loose = learned
    doc = tmp_path / "case.txt"
    doc.write_text(text + "\n", encoding="utf-8")
    code, out = run_cli(str(doc), "--profile", str(loose))
    assert code == expected, out


def test_places_caps_locations_printed_per_phrase(learned, tmp_path):
    _, loose = learned
    doc = tmp_path / "many.txt"
    doc.write_text("\n".join(f"We delve into scan {i}." for i in range(1, 6)) + "\n", encoding="utf-8")
    code, out = run_cli(str(doc), "--profile", str(loose), "--places", "2")
    assert code == 1, out
    section = out.lower().split("stock phrases", 1)[1]
    delve_lines = [line for line in section.splitlines() if "delve" in line]
    assert delve_lines, out
    line = delve_lines[0]
    assert "3 more" in line
    shown = line.split("3 more", 1)[0].split(str(doc).lower(), 1)[1].replace(str(doc).lower(), "")
    assert set(re.findall(r"\d+", shown)) == {"1", "2"}, line


def test_old_profile_without_phrases_still_passes(learned, tmp_path):
    _, loose = learned
    old = json.loads(loose.read_text(encoding="utf-8"))
    old.pop("phrases", None)
    old.pop("phrase_flags", None)
    old_path = tmp_path / "old.json"
    old_path.write_text(json.dumps(old), encoding="utf-8")
    doc = tmp_path / "doc.txt"
    doc.write_text("We delve into a tapestry of seamless planners.\n", encoding="utf-8")
    code, out = run_cli(str(doc), "--profile", str(old_path))
    assert code == 0, out
    assert "not checked" in out.lower()
