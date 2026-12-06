"""Responsibility: prove the G7 mutant generator edits exactly one added line, stays deterministic and scores correctly.
Boundary: pure unit tests on in-memory patches; no git, Docker or network.
"""

from __future__ import annotations

import re
from dataclasses import asdict

import pytest

from kaarkhana.stages.mutate import (
    OPERATORS,
    Mutant,
    code_rows_of,
    generate_mutants,
    run_mutants,
    survivor_critique,
)

RAISE_LINE = '        raise ValueError(f"width must be >= 0, got {width} and not True")'
DOCSTRING_PROSE = "    Widths below zero are an error; if width < 0 nothing is printed."
COMMENT_LINE = "    # Reject nonsense early: width < 0 is a bug."

UTILS_ADDED = [
    "def clamp_width(width: int, minimum: int = 10) -> int:",
    '    """Clamp a terminal width to a sane range.',
    "",
    DOCSTRING_PROSE,
    '    """',
    COMMENT_LINE,
    "    if width < 0:",
    RAISE_LINE,
    "    if width <= minimum and width != 0:",
    "        return minimum",
    "    limit = 80 * 2",
    "    if width > limit or False:",
    "        return limit",
    "    return width - 1",
    "",
    "",
]

PATCH = "\n".join(
    [
        "diff --git a/src/click/utils.py b/src/click/utils.py",
        "index 1111111..2222222 100644",
        "--- a/src/click/utils.py",
        "+++ b/src/click/utils.py",
        f"@@ -20,5 +20,{5 + len(UTILS_ADDED)} @@ def _posixify(name: str) -> str:",
        '     return "-".join(name.split()).lower()',
        " ",
        " ",
        *("+" + line for line in UTILS_ADDED),
        " def safecall(func: t.Callable[P, R]) -> t.Callable[P, t.Optional[R]]:",
        '     """Wraps a function so that it swallows exceptions."""',
        "diff --git a/src/click/termui.py b/src/click/termui.py",
        "index 3333333..4444444 100644",
        "--- a/src/click/termui.py",
        "+++ b/src/click/termui.py",
        "@@ -100,3 +100,6 @@ def hidden_prompt_func(prompt: str) -> str:",
        "     return getpass.getpass(prompt)",
        " ",
        " ",
        "+def _retry_budget(attempts: int) -> int:",
        "+    return attempts * 3 + 1",
        "+",
        "diff --git a/src/click/__init__.py b/src/click/__init__.py",
        "index 5555555..6666666 100644",
        "--- a/src/click/__init__.py",
        "+++ b/src/click/__init__.py",
        "@@ -70,3 +70,4 @@ from .utils import open_file as open_file",
        " from .utils import echo as echo",
        " from .utils import format_filename as format_filename",
        "+from .utils import clamp_width as clamp_width",
        " from .utils import get_app_dir as get_app_dir",
        "diff --git a/CHANGES.rst b/CHANGES.rst",
        "index 7777777..8888888 100644",
        "--- a/CHANGES.rst",
        "+++ b/CHANGES.rst",
        "@@ -5,2 +5,3 @@ Unreleased",
        " ",
        "+-   Add ``clamp_width``; if width < 0 it raises. :pr:`1`",
        " -   Older entry.",
        "",
    ]
)

UTILS = "src/click/utils.py"
TERMUI = "src/click/termui.py"


def _one_hunk(added: list[str], context_before: list[str] | None = None, context_after: list[str] | None = None) -> str:
    before = context_before or []
    after = context_after or []
    old = len(before) + len(after)
    return "\n".join(
        [
            "diff --git a/src/click/core.py b/src/click/core.py",
            "--- a/src/click/core.py",
            "+++ b/src/click/core.py",
            f"@@ -10,{old} +10,{old + len(added)} @@",
            *(" " + c for c in before),
            *("+" + a for a in added),
            *(" " + c for c in after),
            "",
        ]
    )


def _hunk_counts_ok(patch: str) -> bool:
    """Every hunk body matches the line counts in its @@ header."""
    lines = patch.split("\n")
    i = 0
    while i < len(lines):
        m = re.match(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@", lines[i])
        i += 1
        if not m:
            continue
        old, new = int(m.group(1) or 1), int(m.group(2) or 1)
        while old > 0 or new > 0:
            tag = (lines[i] if i < len(lines) else "?")[:1] or " "
            if tag not in " -+":
                return False
            old -= tag in " -"
            new -= tag in " +"
            i += 1
        if old != 0 or new != 0:
            return False
    return True


def _pairs(patch: str) -> dict[tuple[str, str], str]:
    return {(m.operator, m.original.strip()): m.mutated.strip() for m in generate_mutants(patch, max_mutants=100)}


def test_fixture_patch_is_well_formed() -> None:
    assert _hunk_counts_ok(PATCH)


def test_each_mutant_changes_exactly_one_added_line_and_keeps_hunks_valid() -> None:
    original = PATCH.split("\n")
    headers = [line for line in original if line.startswith("@@")]
    mutants = generate_mutants(PATCH, max_mutants=100)
    assert mutants
    for m in mutants:
        mutated = m.patch.split("\n")
        assert len(mutated) == len(original)
        diff = [i for i, (a, b) in enumerate(zip(original, mutated)) if a != b]
        assert len(diff) == 1, m.id
        idx = diff[0]
        assert original[idx].startswith("+") and not original[idx].startswith("+++")
        assert mutated[idx] == "+" + m.mutated
        assert original[idx] == "+" + m.original
        assert m.line_in_patch == idx + 1
        assert [line for line in mutated if line.startswith("@@")] == headers
        assert _hunk_counts_ok(m.patch)


def test_full_mutant_pool_is_exactly_the_expected_line_operator_pairs() -> None:
    assert _pairs(PATCH) == {
        ("cmp_flip", "if width < 0:"): "if width <= 0:",
        ("negate_cond", "if width < 0:"): "if not (width < 0):",
        ("const_tweak", "if width < 0:"): "if width < 1:",
        ("drop_raise", RAISE_LINE.strip()): "pass",
        ("cmp_flip", "if width <= minimum and width != 0:"): "if width < minimum and width != 0:",
        ("bool_flip", "if width <= minimum and width != 0:"): "if width <= minimum or width != 0:",
        ("negate_cond", "if width <= minimum and width != 0:"): "if not (width <= minimum and width != 0):",
        ("const_tweak", "if width <= minimum and width != 0:"): "if width <= minimum and width != 1:",
        ("return_none", "return minimum"): "return None",
        ("const_tweak", "limit = 80 * 2"): "limit = 81 * 2",
        ("arith_flip", "limit = 80 * 2"): "limit = 80 / 2",
        ("drop_stmt", "limit = 80 * 2"): "pass",
        ("cmp_flip", "if width > limit or False:"): "if width >= limit or False:",
        ("bool_flip", "if width > limit or False:"): "if width > limit and False:",
        ("negate_cond", "if width > limit or False:"): "if not (width > limit or False):",
        ("return_none", "return limit"): "return None",
        ("const_tweak", "return width - 1"): "return width - 2",
        ("return_none", "return width - 1"): "return None",
        ("arith_flip", "return width - 1"): "return width + 1",
        ("const_tweak", "return attempts * 3 + 1"): "return attempts * 4 + 1",
        ("return_none", "return attempts * 3 + 1"): "return None",
        ("arith_flip", "return attempts * 3 + 1"): "return attempts / 3 + 1",
    }


def test_rewrites_keep_indentation() -> None:
    by_key = {(m.operator, m.original.strip()): m for m in generate_mutants(PATCH, max_mutants=100)}
    assert by_key[("drop_raise", RAISE_LINE.strip())].mutated == "        pass"
    assert by_key[("negate_cond", "if width < 0:")].mutated == "    if not (width < 0):"
    assert by_key[("return_none", "return limit")].mutated == "        return None"


def test_ids_and_patches_are_deterministic() -> None:
    first = [asdict(m) for m in generate_mutants(PATCH)]
    second = [asdict(m) for m in generate_mutants(PATCH)]
    assert first == second
    assert [m["id"] for m in first] == [f"m{i:02d}" for i in range(1, len(first) + 1)]
    assert [m["line_in_patch"] for m in first] == sorted(m["line_in_patch"] for m in first)


def test_max_mutants_is_respected() -> None:
    assert len(generate_mutants(PATCH)) == 12
    assert len(generate_mutants(PATCH, max_mutants=3)) == 3
    assert generate_mutants(PATCH, max_mutants=0) == []
    assert len(generate_mutants(PATCH, max_mutants=500)) == 22


def test_docstring_comment_def_import_and_non_python_lines_are_never_mutated() -> None:
    forbidden = {
        UTILS_ADDED[0],
        UTILS_ADDED[1],
        DOCSTRING_PROSE,
        UTILS_ADDED[4],
        COMMENT_LINE,
        "def _retry_budget(attempts: int) -> int:",
        "from .utils import clamp_width as clamp_width",
        "",
    }
    for m in generate_mutants(PATCH, max_mutants=100):
        assert m.original not in forbidden
        assert m.file.endswith(".py")
        assert m.file in (UTILS, TERMUI)


def test_round_robin_spreads_over_operators_and_files() -> None:
    one_each = generate_mutants(PATCH, max_mutants=len(OPERATORS))
    assert {m.operator for m in one_each} == set(OPERATORS)
    twelve = generate_mutants(PATCH)
    assert {m.file for m in twelve} == {UTILS, TERMUI}
    assert len({m.line_in_patch for m in one_each}) >= 5


def test_strings_and_for_clauses_are_not_flipped() -> None:
    patch = _one_hunk(
        [
            "def pick(names, wanted):",
            "    for name in names:",
            "        if name in wanted:",
            '            return "x < y and True"',
            "    return [n for n in names if n not in wanted]",
        ]
    )
    assert _pairs(patch) == {
        ("cmp_flip", "if name in wanted:"): "if name not in wanted:",
        ("negate_cond", "if name in wanted:"): "if not (name in wanted):",
        ("return_none", 'return "x < y and True"'): "return None",
        ("cmp_flip", "return [n for n in names if n not in wanted]"): "return [n for n in names if n in wanted]",
        ("return_none", "return [n for n in names if n not in wanted]"): "return None",
    }


def test_multi_line_statements_are_not_broken() -> None:
    patch = _one_hunk(
        [
            "def build(x):",
            "    if x:",
            "        raise ValueError(",
            '            "bad"',
            "        )",
            "    return dict(",
            "        a=1,",
            "    )",
        ]
    )
    assert _pairs(patch) == {
        ("negate_cond", "if x:"): "if not (x):",
        ("const_tweak", "a=1,"): "a=2,",
    }


def test_multi_line_def_header_is_skipped() -> None:
    patch = _one_hunk(
        [
            "def wide(",
            "    width: int = 80,",
            "    strict: bool = True,",
            ") -> int:",
            "    return width * 2",
        ]
    )
    assert _pairs(patch) == {
        ("return_none", "return width * 2"): "return None",
        ("const_tweak", "return width * 2"): "return width * 3",
        ("arith_flip", "return width * 2"): "return width / 2",
    }


def test_lines_inside_a_multi_line_string_are_skipped() -> None:
    patch = _one_hunk(
        [
            "def usage():",
            '    text = """',
            "    if a < b:",
            "        return 1",
            '    """',
            '    return text + "x"',
        ]
    )
    assert _pairs(patch) == {
        ("return_none", 'return text + "x"'): "return None",
        ("arith_flip", 'return text + "x"'): 'return text - "x"',
    }


def test_hunk_that_starts_inside_a_docstring() -> None:
    # Prose added inside a docstring whose opener is above the hunk must not be mutated ...
    patch = _one_hunk(
        ["    Negative widths: if width < 0 it fails."],
        context_before=["    Raises on bad input when width is True."],
        context_after=['    """', "    return width"],
    )
    assert _pairs(patch) == {}
    # ... while code added after that docstring's closer still is.
    code_after = _one_hunk(
        ["    if width > 0:"],
        context_before=["    Raises on bad input when width is True.", '    """'],
        context_after=["    return width"],
    )
    assert ("cmp_flip", "if width > 0:") in _pairs(code_after)


def test_crlf_line_endings_are_preserved() -> None:
    patch = PATCH.replace("\n", "\r\n")
    mutants = generate_mutants(patch, max_mutants=5)
    assert len(mutants) == 5
    for m in mutants:
        original = patch.split("\n")
        mutated = m.patch.split("\n")
        diff = [i for i, (a, b) in enumerate(zip(original, mutated)) if a != b]
        assert len(diff) == 1
        assert mutated[diff[0]] == "+" + m.mutated + "\r"


def _fake_runner(outcomes: dict[str, str]):
    def run(m: Mutant) -> str:
        return outcomes[m.id]

    return run


def test_run_mutants_kill_rate_excludes_invalid() -> None:
    mutants = generate_mutants(PATCH)
    plan = ["invalid"] * 2 + ["killed"] * 7 + ["survived"] * 3
    report = run_mutants(mutants, _fake_runner({m.id: o for m, o in zip(mutants, plan)}))
    assert (report.total, report.killed, report.survived, report.invalid) == (12, 7, 3, 2)
    assert report.kill_rate == pytest.approx(0.7)
    assert [r["outcome"] for r in report.results] == plan
    assert set(report.results[0]) >= {"id", "operator", "file", "original", "mutated", "outcome"}
    assert report.to_dict()["kill_rate"] == report.kill_rate


def test_run_mutants_with_no_valid_mutants_scores_zero() -> None:
    mutants = generate_mutants(PATCH, max_mutants=3)
    report = run_mutants(mutants, lambda m: "invalid")
    assert (report.invalid, report.kill_rate) == (3, 0.0)
    assert run_mutants([], lambda m: "killed").kill_rate == 0.0


def test_run_mutants_rejects_unknown_outcomes() -> None:
    with pytest.raises(ValueError):
        run_mutants(generate_mutants(PATCH, max_mutants=1), lambda m: "timeout")


def test_survivor_critique_lists_survivors_for_the_test_writer() -> None:
    mutants = generate_mutants(PATCH)
    plan = ["killed"] * 9 + ["survived"] * 3
    report = run_mutants(mutants, _fake_runner({m.id: o for m, o in zip(mutants, plan)}))
    text = survivor_critique(report)
    survivors = [r for r in report.results if r["outcome"] == "survived"]
    for r in survivors:
        assert (
            f"In {r['file']}, changing `{r['original']}` to `{r['mutated']}` was not detected by any feature test"
        ) in text
    assert text.startswith("3 of 12 valid mutants")
    short = survivor_critique(report, limit=1)
    assert short.count("was not detected") == 1
    assert "and 2 more surviving mutants" in short
    all_killed = run_mutants(mutants, lambda m: "killed")
    assert survivor_critique(all_killed) == ""


def test_a_patch_of_plain_calls_and_assignments_still_has_mutants() -> None:
    patch = "\n".join([
        "--- a/src/click/core.py",
        "+++ b/src/click/core.py",
        "@@ -1,2 +1,6 @@",
        " def close(self):",
        "+    self._close_callbacks.append(f)",
        "+    self._depth = depth",
        "+    for cb in callbacks:",
        "+        cb()",
        "     pass",
        "",
    ])
    got = {(m.operator, m.original.strip()): m.mutated.strip() for m in generate_mutants(patch, max_mutants=50)}
    assert got[("drop_stmt", "self._close_callbacks.append(f)")] == "pass"
    assert got[("drop_stmt", "cb()")] == "pass"
    assert ("drop_stmt", "for cb in callbacks:") not in got  # block headers are never deleted


def test_bare_annotations_are_not_deleted() -> None:
    patch = "\n".join(["--- a/m.py", "+++ b/m.py", "@@ -1,1 +1,3 @@", " class C:", "+    items: list[int]",
                       "+    size: int = 0", ""])
    got = {(m.operator, m.original.strip()) for m in generate_mutants(patch, max_mutants=50)}
    assert ("drop_stmt", "items: list[int]") not in got  # deleting it changes nothing at run time
    assert ("drop_stmt", "size: int = 0") in got


# The patched file; the hunk below starts inside a's docstring and ends inside b's (the shape that fooled the
# triple-quote guess in the sample run: the docstring line looked like code and the real code like a string).
PATCHED_SRC = "\n".join([
    "class C:",  # 1
    "    def a(self):",  # 2
    '        """Doc start.',  # 3
    "",  # 4
    "        :param x: added doc line. Defaults to 0.",  # 5
    '        """',  # 6
    "        if not self.items:",  # 7
    "            self.stack.callback(self.run)",  # 8
    "        self.items.append(1)",  # 9
    "",  # 10
    "    def b(self):",  # 11
    '        """Next doc',  # 12
    "        continues.",  # 13
    '        """',  # 14
    "        return 1",  # 15
    "",
])
DOC_HUNK = "\n".join([
    "--- a/src/m.py", "+++ b/src/m.py", "@@ -4,6 +4,9 @@",
    " ",
    "+        :param x: added doc line. Defaults to 0.",
    '         """',
    "-        return self.old()",
    "+        if not self.items:",
    "+            self.stack.callback(self.run)",
    "+        self.items.append(1)",
    " ",
    "     def b(self):",
    '         """Next doc',
    "",
])


def test_code_rows_from_the_patched_file_decide_what_is_code() -> None:
    rows = code_rows_of(PATCHED_SRC)
    assert {7, 8, 9, 15} <= rows and not {4, 5, 13} & rows
    exact = {m.original.strip() for m in generate_mutants(DOC_HUNK, max_mutants=50, code_rows={"src/m.py": rows})}
    assert exact == {"if not self.items:", "self.stack.callback(self.run)", "self.items.append(1)"}
    guessed = {m.original.strip() for m in generate_mutants(DOC_HUNK, max_mutants=50)}
    assert "if not self.items:" not in guessed  # the hunk-only guess gets this shape wrong; code_rows fixes it
