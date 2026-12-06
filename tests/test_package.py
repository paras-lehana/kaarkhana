"""Responsibility: check that write_task_package produces a complete, LF-only, reproducible Harbor task directory.
Boundary: stdlib + pytest only; writes into tmp_path, no Docker or Harbor.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from kaarkhana.adapters.click import BASE_COMMIT, ClickAdapter
from kaarkhana.models import Candidate, GateResult, TaskDraft
from kaarkhana.stages.package import write_task_package

PATCH = """diff --git a/src/click/utils.py b/src/click/utils.py
index 1111111..2222222 100644
--- a/src/click/utils.py
+++ b/src/click/utils.py
@@ -1,2 +1,6 @@
 a
 b
+
+
+def probe_answer() -> int:
+    return 42
"""

EXPECTED_FILES = {
    "instruction.md", "task.toml", "environment/Dockerfile", "solution/solve.sh", "solution/solution.patch",
    "tests/test.sh", "tests/score.py", "tests/kk_results.py", "tests/feature/test_kk_probe.py",
    "tests/fail_to_pass.json", "tests/pass_to_pass.json", "evidence.json", "manifest.sha256",
}


def make_draft(title: str = 'Probe "answer" with C:\\path and\ttab') -> TaskDraft:
    cand = Candidate(id="probe", title=title, summary="s", subsystem="utils", change_kind="new_api",
                     surface="python_api", public_api=["click.utils.probe_answer"], files_likely=["src/click/utils.py"],
                     acceptance=["returns 42"], novelty_terms=["probe"], difficulty="S")
    draft = TaskDraft(slug="probe", candidate=cand, instruction_md="# Probe\r\n\r\nAdd `probe_answer`.\r\n",
                      test_path="tests/test_kk_probe.py",
                      test_code="import click.utils\n\n\ndef test_probe_value():\n    assert click.utils.probe_answer() == 42\n",
                      patch=PATCH, f2p=["tests/test_kk_probe.py::test_probe_value"],
                      p2p=["tests/test_basic.py::test_repr", "tests/test_basic.py::test_basic_functionality"])
    draft.gates["oracle"] = GateResult("oracle", True, {"f2p_passed": 1}, 1.5)
    draft.log("test", "packaged")
    return draft


@pytest.fixture
def task_dir(tmp_path: Path) -> Path:
    adapter = ClickAdapter()
    return write_task_package(make_draft(), adapter.spec, adapter, tmp_path / "tasks", evidence={"run": "unit"})


def files_of(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def test_tree(task_dir: Path) -> None:
    assert task_dir.name == "click-probe"
    assert files_of(task_dir) == EXPECTED_FILES


def test_every_file_is_lf_utf8(task_dir: Path) -> None:
    for rel in files_of(task_dir):
        data = (task_dir / rel).read_bytes()
        assert b"\r" not in data, rel
        data.decode("utf-8")
        assert data.endswith(b"\n"), rel


def test_task_toml(task_dir: Path) -> None:
    data = tomllib.loads((task_dir / "task.toml").read_text(encoding="utf-8"))
    assert data["schema_version"] == "1.4"
    assert data["base_commit"] == BASE_COMMIT
    assert data["metadata"]["base_commit"] == BASE_COMMIT
    assert data["metadata"]["repo"] == "pallets/click" and data["metadata"]["license"] == "BSD-3-Clause"
    assert data["metadata"]["f2p_count"] == 1 and data["metadata"]["p2p_count"] == 2
    assert data["task"]["name"] == "kaarkhana/click-probe"
    assert data["task"]["description"] == 'Probe "answer" with C:\\path and\ttab'
    assert "environment_mode" not in data["verifier"] and data["verifier"]["timeout_sec"] == 900.0
    assert data["environment"]["memory_mb"] == 4096


def test_scripts_have_shebang_and_render(task_dir: Path) -> None:
    for rel in ("solution/solve.sh", "tests/test.sh"):
        assert (task_dir / rel).read_text(encoding="utf-8").startswith("#!/bin/bash\n"), rel
    test_sh = (task_dir / "tests/test.sh").read_text(encoding="utf-8")
    for placeholder in ("${BASE_COMMIT}", "${RESTORE_PATHS}", "${TEST_FILE}", "${TEST_COMMAND}"):
        assert placeholder not in test_sh
    assert f"git checkout -q --no-overlay {BASE_COMMIT} -- tests pyproject.toml" in test_sh
    assert 'KK_TEST_FILE="tests/test_kk_probe.py"' in test_sh
    assert "-p kk_results" in test_sh and "PYTHONPATH=/tests" in test_sh
    if os.name != "nt" and shutil.which("bash"):
        subprocess.run(["bash", "-n", str(task_dir / "tests/test.sh")], check=True)


def test_ids_and_evidence(task_dir: Path) -> None:
    p2p = json.loads((task_dir / "tests/pass_to_pass.json").read_text(encoding="utf-8"))
    assert p2p == sorted(p2p) and len(p2p) == 2
    assert json.loads((task_dir / "tests/fail_to_pass.json").read_text(encoding="utf-8")) == [
        "tests/test_kk_probe.py::test_probe_value"]
    ev = json.loads((task_dir / "evidence.json").read_text(encoding="utf-8"))
    assert ev["gates"]["oracle"]["passed"] is True and ev["candidate"]["id"] == "probe"
    assert ev["history"][0]["event"] == "packaged" and ev["evidence"] == {"run": "unit"}
    assert (task_dir / "solution/solution.patch").read_text(encoding="utf-8") == PATCH


def test_manifest_covers_every_file(task_dir: Path) -> None:
    lines = (task_dir / "manifest.sha256").read_text(encoding="utf-8").splitlines()
    listed = {}
    for line in lines:
        digest, rel = line.split("  ", 1)
        listed[rel] = digest
    assert list(listed) == sorted(listed)
    assert set(listed) == EXPECTED_FILES - {"manifest.sha256"}
    for rel, digest in listed.items():
        assert hashlib.sha256((task_dir / rel).read_bytes()).hexdigest() == digest


def test_repackaging_is_byte_identical_and_replaces_dir(tmp_path: Path) -> None:
    adapter = ClickAdapter()
    first = write_task_package(make_draft(), adapter.spec, adapter, tmp_path / "a")
    (first / "stale.txt").write_text("old", encoding="utf-8")
    again = write_task_package(make_draft(), adapter.spec, adapter, tmp_path / "a")
    other = write_task_package(make_draft(), adapter.spec, adapter, tmp_path / "b")
    assert not (again / "stale.txt").exists()
    assert (again / "manifest.sha256").read_bytes() == (other / "manifest.sha256").read_bytes()


def test_gate_timings_do_not_enter_the_package(tmp_path: Path) -> None:
    """A replay takes different wall-clock time; the package must not change because of it."""
    adapter = ClickAdapter()
    slow = make_draft()
    slow.gates["oracle"] = GateResult("oracle", True, {"f2p_passed": 1}, 99.0)
    fast = make_draft()
    fast.log("factory", "done", status=fast.status, seconds=64.8)
    slow.log("factory", "done", status=slow.status, seconds=79.1)  # the one field a replay of `sample` changed
    a = write_task_package(fast, adapter.spec, adapter, tmp_path / "a")
    b = write_task_package(slow, adapter.spec, adapter, tmp_path / "b")
    assert (a / "manifest.sha256").read_bytes() == (b / "manifest.sha256").read_bytes()
    assert '"seconds"' not in (a / "evidence.json").read_text(encoding="utf-8")


def test_a_draft_record_repackages_to_the_same_bytes(tmp_path: Path) -> None:
    """`kaarkhana package` rebuilds shipped packages from runs/<id>/drafts; the record must lose nothing."""
    from kaarkhana.cli import _draft_from_record, _draft_record

    adapter = ClickAdapter()
    draft = make_draft()
    draft.log("factory", "done", status=draft.status, seconds=12.5)
    rec = json.loads(json.dumps(_draft_record(draft)))  # through JSON, as on disk
    again = _draft_from_record(rec, draft.slug, draft.repo_key, draft.p2p)
    a = write_task_package(draft, adapter.spec, adapter, tmp_path / "a")
    b = write_task_package(again, adapter.spec, adapter, tmp_path / "b")
    assert (a / "manifest.sha256").read_bytes() == (b / "manifest.sha256").read_bytes()


@pytest.mark.parametrize("change", [{"f2p": []}, {"p2p": ["tests/test_kk_probe.py::test_probe_value"]},
                                    {"test_path": "tests/../evil; rm -rf /.py"}, {"patch": ""}])
def test_rejects_bad_drafts(tmp_path: Path, change: dict) -> None:
    adapter = ClickAdapter()
    draft = make_draft()
    for key, value in change.items():
        setattr(draft, key, value)
    with pytest.raises(ValueError):
        write_task_package(draft, adapter.spec, adapter, tmp_path)
