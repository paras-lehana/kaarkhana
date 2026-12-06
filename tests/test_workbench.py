"""Workbench time limits: a hung command is killed inside the container, and a hung mutant counts as killed."""

import subprocess
from types import SimpleNamespace

from kaarkhana import workbench as wbmod
from kaarkhana.factory import _mutant_runner


def _bench(tmp_path, calls, rc=0):
    def fake_run(args, **kw):
        calls.append((args, kw))
        return SimpleNamespace(returncode=rc, stdout="out", stderr="")

    wb = wbmod.Workbench.__new__(wbmod.Workbench)
    wb.name, wb.work = "kk-wb-test", tmp_path
    wb.adapter = SimpleNamespace(test_command=lambda paths, results, plugin: f"pytest {paths} {results}")
    return wb, fake_run


def test_commands_run_under_timeout_inside_the_container(tmp_path, monkeypatch):
    calls = []
    wb, fake = _bench(tmp_path, calls)
    monkeypatch.setattr(subprocess, "run", fake)
    wb.sh("echo hi", timeout=30)
    args, kw = calls[0]
    assert args[:2] == ["docker", "exec"] and args[4] == "kk-wb-test"
    assert args[2:4] == ["-e", "PYTHONHASHSEED=0"]  # pytest's dict/set diffs print in hash order
    assert args[5:9] == ["timeout", "-k", "10", "30"]
    assert kw["timeout"] > 30  # the host-side limit is only a backstop


def test_a_timed_out_test_run_has_no_outcomes(tmp_path, monkeypatch):
    calls = []
    wb, fake = _bench(tmp_path, calls, rc=124)
    monkeypatch.setattr(subprocess, "run", fake)
    outcomes, tail = wb.run_tests(["tests/test_kk.py"])
    assert outcomes == {} and "timed out after 90s" in tail
    assert calls[0][0][8] == str(wbmod.FEATURE_TIMEOUT_S)


class _HungBench:
    def reset(self):
        pass

    def apply(self, patch, name="change.patch"):
        return True, ""

    def sh(self, cmd):
        return 0, ""

    def put(self, path, text):
        pass

    def run_tests(self, paths=None):
        return {}, "[kaarkhana: command timed out after 90s and was killed]"


def test_a_mutant_that_hangs_is_killed():
    draft = SimpleNamespace(test_path="tests/test_kk.py", test_code="", f2p=["tests/test_kk.py::test_f"])
    mutant = SimpleNamespace(patch="+++ b/src/click/core.py\n")
    assert _mutant_runner(_HungBench(), draft)(mutant) == "killed"
