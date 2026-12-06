"""P0: profile the base commit. Run the whole suite several times; only tests that pass every time are regression
(pass_to_pass) candidates, so a flaky test can never turn a correct solution into reward 0.

Responsibility: base-suite evidence. Boundary: uses a Workbench; no model calls.
"""

from __future__ import annotations

import time
from typing import Any

from kaarkhana.workbench import Workbench


def profile_base(wb: Workbench, runs: int = 3) -> dict[str, Any]:
    t0 = time.time()
    outcomes: list[dict[str, str]] = []
    for _ in range(runs):
        wb.reset()
        res, _tail = wb.run_tests()
        outcomes.append(res)
    ids = set().union(*outcomes)
    stable = sorted(t for t in ids if all(o.get(t) == "passed" for o in outcomes))
    flaky = sorted(t for t in ids if len({o.get(t) for o in outcomes}) > 1)
    failing = sorted(t for t in ids if all(o.get(t) in ("failed", "error", "collection_error") for o in outcomes))
    other = sorted(t for t in ids if t not in stable and t not in flaky and t not in failing)
    return {
        "runs": runs,
        "tests_seen": len(ids),
        "stable_passing": len(stable),
        "flaky": flaky,
        "failing_at_base": failing,
        "skipped_or_xfail": len(other),
        "seconds": round(time.time() - t0, 1),
        "p2p": stable,
    }
