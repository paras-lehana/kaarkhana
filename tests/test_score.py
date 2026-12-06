"""Responsibility: pin the Innodata reward rule in templates/score.py and the outcomes the kk_results plugin feeds it.
Boundary: stdlib + pytest only; runs score.py and an inner pytest as subprocesses, no Docker.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

TEMPLATES = Path(__file__).resolve().parent.parent / "kaarkhana" / "templates"
SCORE = TEMPLATES / "score.py"
F2P = ["t.py::test_a", "t.py::test_b", "t.py::test_c"]
P2P = ["old.py::test_x", "old.py::test_y"]


def score(tmp_path: Path, results: dict[str, str] | None, f2p: list[str] = F2P, p2p: list[str] = P2P,
          raw_results: str | None = None) -> tuple[str, dict]:
    """Run score.py as Harbor's test.sh does; return (reward.txt text, report)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    res = tmp_path / "results.json"
    if raw_results is not None:
        res.write_text(raw_results, encoding="utf-8")
    elif results is not None:
        res.write_text(json.dumps(results), encoding="utf-8")
    (tmp_path / "f2p.json").write_text(json.dumps(f2p), encoding="utf-8")
    (tmp_path / "p2p.json").write_text(json.dumps(p2p), encoding="utf-8")
    proc = subprocess.run([sys.executable, str(SCORE), "--results", str(res), "--f2p", str(tmp_path / "f2p.json"),
                           "--p2p", str(tmp_path / "p2p.json"), "--reward", str(tmp_path / "out" / "reward.txt"),
                           "--report", str(tmp_path / "out" / "report.json")], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    reward = (tmp_path / "out" / "reward.txt").read_bytes().decode("utf-8")
    return reward, json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))


def all_passed(ids: list[str]) -> dict[str, str]:
    return {i: "passed" for i in ids}


def test_all_pass_is_one(tmp_path: Path) -> None:
    reward, report = score(tmp_path, all_passed(F2P + P2P))
    assert reward == "1.0\n"
    assert report["fail_to_pass"]["passed"] == 3 and report["pass_to_pass"]["failing"] == {}


def test_missing_results_file_is_zero(tmp_path: Path) -> None:
    reward, report = score(tmp_path, None)
    assert reward == "0.0\n"
    assert "results" in report["reason"]


def test_malformed_results_file_is_zero(tmp_path: Path) -> None:
    assert score(tmp_path, None, raw_results="{not json")[0] == "0.0\n"
    assert score(tmp_path, None, raw_results='["passed"]')[0] == "0.0\n"


def test_p2p_missing_is_zero(tmp_path: Path) -> None:
    results = all_passed(F2P + P2P[:1])
    reward, report = score(tmp_path, results)
    assert reward == "0.0\n"
    assert report["pass_to_pass"]["failing"] == {P2P[1]: "missing"}


@pytest.mark.parametrize("outcome", ["failed", "error", "skipped", "xfailed", "xpassed", "collection_error"])
def test_p2p_not_passed_is_zero(tmp_path: Path, outcome: str) -> None:
    results = {**all_passed(F2P + P2P), P2P[0]: outcome}
    reward, report = score(tmp_path, results)
    assert reward == "0.0\n"
    assert report["pass_to_pass"]["failing"] == {P2P[0]: outcome}


def test_partial_f2p_is_fraction(tmp_path: Path) -> None:
    results = {**all_passed(F2P + P2P), F2P[1]: "failed"}
    reward, report = score(tmp_path, results)
    assert reward == "0.6666666666666666\n"
    assert float(reward) == pytest.approx(2 / 3)
    assert report["fail_to_pass"]["failing"] == {F2P[1]: "failed"}


def test_half_f2p_and_missing_f2p(tmp_path: Path) -> None:
    results = all_passed([F2P[0]] + P2P)
    assert score(tmp_path, results, f2p=F2P[:2])[0] == "0.5\n"


def test_no_f2p_passing_is_zero(tmp_path: Path) -> None:
    results = {**{i: "failed" for i in F2P}, **all_passed(P2P)}
    assert score(tmp_path, results)[0] == "0.0\n"


def test_empty_f2p_is_zero(tmp_path: Path) -> None:
    assert score(tmp_path, all_passed(P2P), f2p=[])[0] == "0.0\n"


def test_empty_p2p_still_scores(tmp_path: Path) -> None:
    assert score(tmp_path, all_passed(F2P), p2p=[])[0] == "1.0\n"


def test_failing_list_is_capped(tmp_path: Path) -> None:
    many = [f"t.py::test_{i}" for i in range(80)]
    reward, report = score(tmp_path, all_passed(P2P), f2p=many)
    assert reward == "0.0\n"
    assert report["fail_to_pass"]["not_passed"] == 80 and len(report["fail_to_pass"]["failing"]) == 50


PLUGIN_SAMPLE = '''import pytest

@pytest.fixture
def broken_setup():
    raise RuntimeError("setup")

@pytest.fixture
def broken_teardown():
    yield
    raise RuntimeError("teardown")

def test_pass(): pass
def test_fail(): assert False
def test_skip(): pytest.skip("no")
@pytest.mark.xfail(reason="x")
def test_xfail(): assert False
@pytest.mark.xfail(reason="x")
def test_xpass(): pass
def test_setup_error(broken_setup): pass
def test_teardown_error(broken_teardown): pass
@pytest.mark.parametrize("v", [1, 2])
def test_param(v): assert v == 1
'''


def test_plugin_outcomes_feed_score(tmp_path: Path) -> None:
    """The plugin's outcome map, run through score.py, gives the expected verdicts."""
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "test_sample.py").write_text(PLUGIN_SAMPLE, encoding="utf-8")
    (proj / "test_broken.py").write_text("import does_not_exist_kk\n", encoding="utf-8")
    results = tmp_path / "logs" / "results.json"
    env = {**os.environ, "KK_RESULTS": str(results), "PYTHONPATH": str(TEMPLATES)}
    subprocess.run([sys.executable, "-m", "pytest", "-p", "kk_results", "-p", "no:cacheprovider", "-q",
                    "--continue-on-collection-errors", "."], cwd=proj, env=env, capture_output=True, text=True)
    got = json.loads(results.read_text(encoding="utf-8"))
    assert got == {
        "test_broken.py": "collection_error",
        "test_sample.py::test_fail": "failed",
        "test_sample.py::test_param[1]": "passed",
        "test_sample.py::test_param[2]": "failed",
        "test_sample.py::test_pass": "passed",
        "test_sample.py::test_setup_error": "error",
        "test_sample.py::test_skip": "skipped",
        "test_sample.py::test_teardown_error": "error",
        "test_sample.py::test_xfail": "xfailed",
        "test_sample.py::test_xpass": "xpassed",
    }
    f2p = ["test_sample.py::test_pass", "test_sample.py::test_param[2]"]
    assert score(tmp_path / "s1", got, f2p=f2p, p2p=["test_sample.py::test_param[1]"])[0] == "0.5\n"
    assert score(tmp_path / "s2", got, f2p=f2p, p2p=["test_sample.py::test_teardown_error"])[0] == "0.0\n"
    assert score(tmp_path / "s3", got, f2p=f2p, p2p=["test_broken.py::test_anything"])[0] == "0.0\n"
