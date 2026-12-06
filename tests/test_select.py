"""Responsibility: prove the variation selector rejects re-skinned near-duplicates and spreads tasks over the grid.
Boundary: pure unit tests on in-memory Candidate records; no LLM, files or network.
"""

from __future__ import annotations

import random

from kaarkhana.models import Candidate
from kaarkhana.stages.select import (
    axis_overlap,
    conflict,
    file_jaccard,
    pair_distance,
    select,
    text_cosine,
)


def _c(
    id: str,
    title: str,
    summary: str,
    cell: tuple[str, str, str],
    files: list[str],
    acceptance: list[str],
) -> Candidate:
    subsystem, change_kind, surface = cell
    return Candidate(
        id=id,
        title=title,
        summary=summary,
        subsystem=subsystem,
        change_kind=change_kind,
        surface=surface,
        public_api=[],
        files_likely=files,
        acceptance=acceptance,
        novelty_terms=[],
    )


DIVERSE = [
    _c(
        "c1",
        "Duration parameter type",
        "Provide click.Duration, which converts strings like 1h30m into a timedelta.",
        ("types", "new_param_type", "cli_parsing"),
        ["src/click/types.py"],
        ["--timeout 90s yields timedelta(seconds=90)", "an unknown unit fails with a usage error"],
    ),
    _c(
        "c2",
        "Prompt retry limit",
        "click.prompt gains max_attempts; after that many rejected answers the prompt aborts.",
        ("termui", "new_attribute", "interactive_prompt"),
        ["src/click/termui.py"],
        ["three invalid answers with max_attempts=3 abort", "a valid answer on attempt two is returned"],
    ),
    _c(
        "c3",
        "Runner output timeline",
        "CliRunner.invoke records every echoed line in result.timeline with its stream name.",
        ("testing", "new_api", "test_harness"),
        ["src/click/testing.py"],
        ["stdout and stderr lines appear in order", "timeline is empty for a silent command"],
    ),
    _c(
        "c4",
        "Hide completion descriptions",
        "Setting CLICK_COMPLETE_NO_HELP drops descriptions from zsh completion output.",
        ("completion", "output_format", "environment"),
        ["src/click/shell_completion.py"],
        ["zsh items carry only names when the variable is 1", "bash output is unchanged"],
    ),
    _c(
        "c5",
        "Closest subcommand suggestion",
        "When an unknown subcommand is typed, the error message suggests the closest existing name.",
        ("commands", "error_behaviour", "help_text"),
        ["src/click/core.py"],
        ["typing 'stauts' suggests 'status'", "no suggestion when nothing is close"],
    ),
]

MARQUEE_A = _c(
    "m1",
    "Black Friday marquee in help",
    "Show a Black Friday sale marquee banner above the help page of every command.",
    ("help", "output_format", "help_text"),
    ["src/click/formatting.py", "src/click/core.py"],
    ["--help output starts with the Black Friday marquee banner"],
)
MARQUEE_B = _c(
    "m2",
    "Christmas marquee in help",
    "Show a Christmas sale marquee banner above the help page of every command.",
    ("help", "output_format", "help_text"),
    ["src/click/formatting.py", "src/click/core.py"],
    ["--help output starts with the Christmas marquee banner"],
)


def test_similarity_measures() -> None:
    assert text_cosine("Duration parameter type", "duration PARAMETER type") == 1.0
    assert text_cosine("prompt retry limit", "shell completion output") == 0.0
    assert text_cosine("the and for", "the and for") == 0.0  # only stopwords
    assert file_jaccard(["src/click/core.py", "src/click/types.py"], ["./src/click/core.py"]) == 0.5
    assert file_jaccard([], []) == 0.0
    assert axis_overlap(MARQUEE_A, MARQUEE_B) == 3
    assert axis_overlap(DIVERSE[0], DIVERSE[1]) == 0
    assert pair_distance(MARQUEE_A, MARQUEE_A) == 0.0
    assert 0.0 <= pair_distance(MARQUEE_A, MARQUEE_B) < 0.2
    assert pair_distance(DIVERSE[0], DIVERSE[1]) > 0.9


def test_conflict_reasons() -> None:
    why = conflict(MARQUEE_A, MARQUEE_B)
    assert why is not None
    assert "shares subsystem (help), change_kind (output_format) and surface (help_text)" in why
    assert "text cosine" in why and "touched-file Jaccard" in why
    assert conflict(DIVERSE[0], DIVERSE[1]) is None
    same_files_other_subsystem = _c("x", "Alpha", "Beta gamma.", ("options", "new_api", "python_api"), ["src/click/types.py"], [])
    assert conflict(DIVERSE[0], same_files_other_subsystem) is None


def test_marquee_near_duplicates_keep_only_one_with_a_recorded_reason() -> None:
    report = select(DIVERSE + [MARQUEE_A, MARQUEE_B], n=6)
    ids = [c.id for c in report.selected]
    assert len(ids) == 6 and report.shortfall == 0
    assert ("m1" in ids) != ("m2" in ids)
    kept, dropped = ("m1", "m2") if "m1" in ids else ("m2", "m1")
    [rej] = [r for r in report.rejected if r["id"] == dropped]
    assert rej["kind"] == "near-duplicate"
    assert rej["reason"].startswith(f"near-duplicate of {kept}")
    assert "shares" in rej["reason"]
    assert rej["title"]


def test_off_grid_and_invalid_candidates_are_rejected() -> None:
    off = _c("x1", "Desktop window", "A GUI front end.", ("types", "new_api", "gui"), ["src/click/gui.py"], [])
    report = select(DIVERSE + [off], n=6, invalid_ids={"c3"})
    ids = {c.id for c in report.selected}
    assert "x1" not in ids and "c3" not in ids
    kinds = {r["id"]: r["kind"] for r in report.rejected}
    assert kinds["x1"] == "off-grid" and kinds["c3"] == "invalid"
    assert next(r for r in report.rejected if r["id"] == "x1")["reason"].startswith("off-grid")
    assert report.shortfall == 2


def test_selection_is_deterministic_regardless_of_input_order() -> None:
    pool = DIVERSE + [MARQUEE_A, MARQUEE_B]
    baseline = select(pool, n=6)
    for seed in range(5):
        shuffled = list(pool)
        random.Random(seed).shuffle(shuffled)
        again = select(shuffled, n=6)
        assert again.to_dict() == baseline.to_dict()
        assert again.to_markdown() == baseline.to_markdown()


def test_five_diverse_candidates_are_all_selected() -> None:
    report = select(DIVERSE, n=5)
    assert sorted(c.id for c in report.selected) == ["c1", "c2", "c3", "c4", "c5"]
    assert report.shortfall == 0 and report.rejected == []
    assert len(report.pairwise) == 10
    assert all(p["overlap"] == 0 for p in report.pairwise)
    cov = report.coverage
    assert (cov["subsystems"], cov["change_kinds"], cov["surfaces"], cov["cells"]) == (5, 5, 5, 5)


def test_extra_candidates_beyond_n_are_marked_not_needed() -> None:
    report = select(DIVERSE, n=3)
    assert len(report.selected) == 3 and report.shortfall == 0
    assert sorted(r["kind"] for r in report.rejected) == ["not-needed", "not-needed"]


def test_shortfall_is_reported_and_never_relaxed() -> None:
    report = select(DIVERSE + [MARQUEE_A, MARQUEE_B], n=10)
    assert len(report.selected) == 6
    assert report.shortfall == 4
    md = report.to_markdown()
    assert "Shortfall: 4" in md
    assert report.to_dict()["shortfall"] == 4
    assert select([], n=3).shortfall == 3


def test_markdown_has_grid_pairwise_rejections_and_rule() -> None:
    report = select(DIVERSE + [MARQUEE_A, MARQUEE_B], n=6)
    md = report.to_markdown()
    assert md.startswith("# Variation evidence")
    assert "| # | Title | Subsystem | Change kind | Surface | Files |" in md
    assert "| A | B | Distance | Shared axes | Text cosine | File Jaccard |" in md
    assert "Min " in md and "mean " in md
    assert "## Rejected candidates" in md and "near-duplicate of" in md
    assert "## Rule" in md and "re-skinned" in md
    for c in report.selected:
        assert c.title in md


def test_later_wave_backfills_a_near_duplicate_of_a_rejected_task() -> None:
    """Variation must hold among shipped tasks: a candidate that only clashed with a task that was later rejected
    becomes eligible in the next wave, while one that clashes with a shipped task stays out."""
    shipped = _c("a-table", "Echo a table", "Print rows as an aligned table.", ("utils", "new_api", "python_api"),
                 ["src/click/utils.py"], ["columns align"])
    failed = _c("b-mask", "Mask character", "Custom mask for hidden prompt input.",
                ("termui", "new_attribute", "interactive_prompt"), ["src/click/termui.py"], ["mask shown"])
    twin_of_failed = _c("c-menu", "Select menu", "Pick one of several choices in an interactive prompt.",
                        ("termui", "new_attribute", "interactive_prompt"), ["src/click/termui.py"], ["menu shown"])
    twin_of_shipped = _c("d-grid", "Echo a grid", "Print a grid of values with borders.",
                         ("utils", "new_api", "python_api"), ["src/click/utils.py"], ["borders drawn"])
    wave1 = select([shipped, failed, twin_of_failed, twin_of_shipped], 2)
    assert {c.id for c in wave1.selected} == {"a-table", "b-mask"}
    # b-mask was built and rejected; the next wave keeps a-table and may backfill c-menu, never d-grid.
    wave2 = select([twin_of_failed, twin_of_shipped], 2, keep=[shipped])
    assert [c.id for c in wave2.selected] == ["c-menu"]
    assert any(r["id"] == "d-grid" and r["kind"] == "near-duplicate" and "a-table" in r["reason"]
               for r in wave2.rejected)
    assert wave2.shortfall == 1
