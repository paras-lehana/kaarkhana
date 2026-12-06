"""Responsibility: turn per-test outcomes into the Innodata reward (0 if any P2P test is not passed, else passed F2P / len(F2P)).
Boundary: stdlib only; reads JSON, writes reward.txt and report.json, never runs tests and always exits 0.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PASSED = "passed"
MAX_LISTED = 50


def load_results(path: Path) -> dict[str, str] | None:
    """`{node_id: outcome}` from the plugin, or None when the file is missing, unreadable or malformed."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return {str(k): str(v) for k, v in data.items()}


def load_ids(path: Path) -> list[str] | None:
    """A JSON list of node ids (deduplicated, order kept), or None when it cannot be read."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, list):
        return None
    return list(dict.fromkeys(str(x) for x in data))


def summarise(ids: list[str], results: dict[str, str]) -> dict[str, Any]:
    """Counts for one id list plus up to MAX_LISTED ids that did not pass, with their outcome."""
    not_passed = {i: results.get(i, "missing") for i in ids if results.get(i) != PASSED}
    return {
        "total": len(ids),
        "passed": len(ids) - len(not_passed),
        "not_passed": len(not_passed),
        "failing": dict(list(not_passed.items())[:MAX_LISTED]),
    }


def compute(results: dict[str, str] | None, f2p: list[str] | None, p2p: list[str] | None) -> tuple[float, dict[str, Any]]:
    """The reward and a report explaining it."""
    if results is None or f2p is None or p2p is None:
        missing = [n for n, v in (("results", results), ("fail_to_pass", f2p), ("pass_to_pass", p2p)) if v is None]
        return 0.0, {"reward": 0.0, "reason": f"unreadable input: {', '.join(missing)}"}
    f2p_sum, p2p_sum = summarise(f2p, results), summarise(p2p, results)
    if p2p_sum["not_passed"]:
        reward, reason = 0.0, "regression: a pass_to_pass test did not pass"
    elif not f2p:
        reward, reason = 0.0, "no fail_to_pass tests"
    else:
        reward, reason = f2p_sum["passed"] / len(f2p), "fraction of fail_to_pass tests passed"
    counts: dict[str, int] = {}
    for outcome in results.values():
        counts[outcome] = counts.get(outcome, 0) + 1
    report = {"reward": reward, "reason": reason, "fail_to_pass": f2p_sum, "pass_to_pass": p2p_sum,
              "outcome_counts": dict(sorted(counts.items())), "tests_recorded": len(results)}
    return reward, report


def write_reward(path: Path, reward: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{float(reward)!r}\n", encoding="utf-8", newline="\n")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results", type=Path, required=True)
    p.add_argument("--f2p", type=Path, required=True)
    p.add_argument("--p2p", type=Path, required=True)
    p.add_argument("--reward", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    return p.parse_args(argv)


def run(args: argparse.Namespace) -> float:
    reward, report = compute(load_results(args.results), load_ids(args.f2p), load_ids(args.p2p))
    write_reward(args.reward, reward)
    try:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8", newline="\n")
    except OSError as exc:
        print(f"score.py: could not write report: {exc}", file=sys.stderr)
    print(f"reward={reward!r} ({report['reason']})")
    return reward


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        run(args)
    except Exception as exc:  # noqa: BLE001 - always leave a reward behind
        print(f"score.py: {type(exc).__name__}: {exc}; writing 0.0", file=sys.stderr)
        try:
            write_reward(args.reward, 0.0)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
