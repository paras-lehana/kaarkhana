"""Responsibility: pytest plugin (load with `-p kk_results`) that records one outcome per test node id as JSON.
Boundary: only observes reports and writes $KK_RESULTS at session end; never changes outcomes or raises into pytest.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

DEFAULT_RESULTS = "/logs/verifier/results.json"

#: node id -> one of passed, failed, skipped, xfailed, xpassed, error, collection_error
_OUTCOMES: dict[str, str] = {}


def _warn(where: str, exc: BaseException) -> None:
    try:
        sys.stderr.write(f"kk_results: {where} ignored {type(exc).__name__}: {exc}\n")
    except Exception:  # noqa: BLE001 - a plugin must never break the run
        pass


def _call_outcome(report: Any) -> str:
    """Outcome of the test body itself, with xfail/xpass spelled out."""
    if hasattr(report, "wasxfail"):
        return "xfailed" if report.skipped else "xpassed"
    return str(report.outcome)


def _setup_outcome(report: Any) -> str | None:
    """A failed fixture is an error; a skip during setup is a skip; a passed setup records nothing."""
    if report.failed:
        return "error"
    if report.skipped:
        return "xfailed" if hasattr(report, "wasxfail") else "skipped"
    return None


def record(report: Any) -> None:
    """Fold one runtest report (setup, call or teardown phase) into `_OUTCOMES`."""
    nodeid = str(report.nodeid)
    if report.when == "setup":
        outcome = _setup_outcome(report)
    elif report.when == "call":
        outcome = _call_outcome(report)
    else:  # teardown: only a failure changes the verdict
        outcome = "error" if report.failed else None
    if outcome is not None:
        _OUTCOMES[nodeid] = outcome


def pytest_runtest_logreport(report: Any) -> None:
    try:
        record(report)
    except Exception as exc:  # noqa: BLE001
        _warn("runtest_logreport", exc)


def pytest_collectreport(report: Any) -> None:
    try:
        if report.failed:
            _OUTCOMES[str(report.nodeid)] = "collection_error"
    except Exception as exc:  # noqa: BLE001
        _warn("collectreport", exc)


def write_results(path: str | os.PathLike[str]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(_OUTCOMES, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def pytest_sessionfinish(session: Any, exitstatus: Any) -> None:
    try:
        write_results(os.environ.get("KK_RESULTS") or DEFAULT_RESULTS)
    except Exception as exc:  # noqa: BLE001
        _warn("sessionfinish", exc)
