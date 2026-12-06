"""Responsibility: derive deterministic one-line mutants of a reference patch's added lines and score them (gate G7).
Boundary: pure text processing; applying a mutant and running the tests is the injected runner's job (no I/O here).
"""

from __future__ import annotations

import io
import re
import tokenize
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

# Fixed operator order: round-robin selection walks this order, so the chosen set is stable and diverse.
OPERATORS = ("cmp_flip", "bool_flip", "negate_cond", "const_tweak", "return_none", "drop_raise", "arith_flip",
             "drop_stmt")
OUTCOMES = ("killed", "survived", "invalid")

_HUNK_RE = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_SKIP_KIND_RE = re.compile(r"^(?:async\s+def\s|def\s|class\s|@|import\s|from\s)")
_CMP_RE = re.compile(r"<<=?|>>=?|->|<=|>=|==|!=|<|>| not in | in | is not | is ")
_CMP_SWAP = {
    "<=": "<", "<": "<=", ">=": ">", ">": ">=", "==": "!=", "!=": "==",
    " not in ": " in ", " in ": " not in ", " is not ": " is ", " is ": " is not ",
}
_FOR_IN_RE = re.compile(r"\b(?:for|in)\b")
_BOOL_RE = re.compile(r"\bTrue\b|\bFalse\b| and | or ")
_BOOL_SWAP = {"True": "False", "False": "True", " and ": " or ", " or ": " and "}
_COND_RE = re.compile(r"^\s*(?:if|elif|while)\b\s*(.+?)\s*:\s*$")
_INT_RE = re.compile(r"(?<![\w.])\d+(?![\w.])")
_RETURN_RE = re.compile(r"^(\s*)return\s+(\S.*?)\s*$")
_RAISE_RE = re.compile(r"^(\s*)raise\s+\S")
_ARITH_RE = re.compile(r" [+*-] ")
_ARITH_SWAP = {" + ": " - ", " - ": " + ", " * ": " / "}
# Statement deletion never touches control flow, block headers or lines other operators already cover.
_KEEP_STMT_RE = re.compile(r"^\s*(?:return|raise|pass|break|continue|global|nonlocal|yield|else|elif|if|for|"
                           r"while|try|except|finally|with|async|match|case)\b")
_ANNOTATION_RE = re.compile(r"^\s*[A-Za-z_][\w.]*\s*:")
_MASK = "\0"


@dataclass
class Mutant:
    """One deliberately broken variant of the reference patch: exactly one `+` line differs."""

    id: str
    operator: str
    file: str
    line_in_patch: int  # 1-based line number of the mutated `+` line in the patch text
    original: str  # source line as added by the patch (no `+`, no line ending)
    mutated: str
    patch: str  # the complete mutated unified diff, applicable to the same base commit


@dataclass
class MutationReport:
    """Outcome of running every mutant against the feature tests."""

    total: int
    killed: int
    survived: int
    invalid: int
    kill_rate: float  # killed / (killed + survived); invalid mutants are excluded
    results: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class _Added:
    index: int  # 0-based index into patch.split("\n")
    file: str
    text: str
    eol: str  # "\r" when the patch uses CRLF line endings, else ""
    mutable: bool
    stmt_start: bool  # line starts at bracket depth 0, so if/return/raise rewrites are safe


@dataclass(frozen=True)
class _Candidate:
    operator: str
    added: _Added
    mutated: str


# ---------------------------------------------------------------- line scanning


def _scan(text: str, state: str | None) -> tuple[str, int, str | None, bool]:
    """Mask string contents and comments with NUL (same length as `text`).

    Returns (masked, code_end, end_state, hit_triple): code_end is where a trailing comment starts, end_state is the
    open triple-quote delimiter after this line (or None), hit_triple is True if the line opens or closes one.
    """
    out = list(text)
    n = len(text)
    i = 0
    code_end = n
    hit = False
    while i < n:
        if state is not None:
            j = text.find(state, i)
            stop = n if j < 0 else j + 3
            out[i:stop] = _MASK * (stop - i)
            if j < 0:
                break
            hit = True
            state = None
            i = stop
            continue
        ch = text[i]
        if ch == "#":
            code_end = i
            out[i:] = _MASK * (n - i)
            break
        if ch in "\"'":
            if text.startswith(ch * 3, i):
                hit = True
                state = ch * 3
                out[i : i + 3] = _MASK * 3
                i += 3
                continue
            j = i + 1
            while j < n and text[j] != ch:
                j += 2 if text[j] == "\\" else 1
            end = min(j, n)
            out[i + 1 : end] = _MASK * (end - i - 1)
            i = end + 1
            continue
        i += 1
    return "".join(out), code_end, state, hit


def _brackets(code: str) -> tuple[int, int]:
    """(net depth change, lowest running depth) of the brackets in already-masked code."""
    depth = low = 0
    for ch in code:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            low = min(low, depth)
    return depth, low


def _hunk_start_state(texts: list[str]) -> str | None:
    """Guess whether a hunk starts inside a triple-quoted string (odd number of triple quotes in the hunk)."""
    state: str | None = None
    first_delim: str | None = None
    last_hit = ""
    for t in texts:
        _, _, after, hit = _scan(t, state)
        if hit:
            if first_delim is None:
                spots = [(t.find(d), d) for d in ('"""', "'''") if t.find(d) >= 0]
                first_delim = min(spots)[1] if spots else '"""'
            last_hit = t
        state = after
    if state is None:
        return None
    tail_from = max(last_hit.rfind('"""'), last_hit.rfind("'''")) + 3
    if last_hit[tail_from:].strip():
        return None  # the last triple quote opens a string with text after it: the hunk ends inside a string
    return first_delim  # the unmatched quote is a closer: the hunk starts inside a string


# ---------------------------------------------------------------- patch parsing


def _path(header: str) -> str:
    raw = header[4:].rstrip("\r").split("\t")[0].strip()
    return raw[2:] if raw.startswith(("a/", "b/")) else raw


def _hunks(lines: list[str]) -> list[tuple[str, int, list[tuple[int, str, str]]]]:
    """Split a unified diff into (file, first new-file line, [(patch index, tag, body)]) hunks using the hunk
    line counts."""
    hunks: list[tuple[str, int, list[tuple[int, str, str]]]] = []
    file = ""
    old_rem = new_rem = 0
    for i, raw in enumerate(lines):
        if old_rem > 0 or new_rem > 0:
            tag = raw[:1] or " "
            if tag == "\\":
                continue
            if tag in " -+":
                hunks[-1][2].append((i, tag, raw[1:]))
                old_rem -= tag in " -"
                new_rem -= tag in " +"
                continue
            old_rem = new_rem = 0  # malformed hunk: fall through to header parsing
        if raw.startswith("diff --git "):
            file = ""
        elif raw.startswith("--- ") and _path(raw) != "/dev/null":
            file = _path(raw)
        elif raw.startswith("+++ ") and _path(raw) != "/dev/null":
            file = _path(raw)
        else:
            m = _HUNK_RE.match(raw)
            if m:
                old_rem = int(m.group(1) if m.group(1) is not None else 1)
                new_rem = int(m.group(3) if m.group(3) is not None else 1)
                hunks.append((file, int(m.group(2)), []))
    return hunks


def code_rows_of(src: str) -> set[int] | None:
    """1-based rows of `src` that hold code (a NAME, NUMBER or OP token); docstring interiors, string-only
    continuation lines and comments hold none. None when the source does not tokenize."""
    try:
        return {tok.start[0] for tok in tokenize.generate_tokens(io.StringIO(src).readline)
                if tok.type in (tokenize.NAME, tokenize.NUMBER, tokenize.OP)}
    except (tokenize.TokenError, SyntaxError):
        return None


def _added_lines(lines: list[str], code_rows: dict[str, set[int]] | None = None) -> list[_Added]:
    """Every `+` line of the patch with whether it is safe and meaningful to mutate.

    `code_rows` (file -> rows of the PATCHED file that hold code, from `code_rows_of`) makes this exact. Without it,
    whether a hunk starts inside a docstring is guessed from the hunk's own triple quotes, and a hunk that starts
    inside one docstring and ends inside the next one fools that guess (it once marked a whole method as string)."""
    added: list[_Added] = []
    for file, new_start, body in _hunks(lines):
        new_side = [(i, tag, b[:-1] if b.endswith("\r") else b, "\r" if b.endswith("\r") else "") for i, tag, b in body if tag != "-"]
        rows = None if code_rows is None else code_rows.get(file)
        state = _hunk_start_state([t for _, _, t, _ in new_side]) if rows is None else None
        depth = 0
        header_open = False  # inside a multi-line def/class/decorator/import header
        for k, (i, tag, text, eol) in enumerate(new_side):
            if rows is not None:
                if new_start + k not in rows:  # no code on this row of the patched file: never mutated
                    if tag == "+":
                        added.append(_Added(i, file, text, eol, False, depth == 0))
                    continue
                state = None
            in_string = state is not None
            masked, code_end, state, hit = _scan(text, state)
            code = masked[:code_end]
            stmt_start = depth == 0
            skip_kind = stmt_start and bool(_SKIP_KIND_RE.match(code.lstrip()))
            skipped = in_string or hit or header_open or skip_kind or not code.strip()
            depth = max(0, depth + _brackets(code)[0])
            header_open = (header_open or skip_kind) and depth > 0
            if tag == "+":
                mutable = file.endswith(".py") and not skipped
                added.append(_Added(i, file, text, eol, mutable, stmt_start))
    return added


# ---------------------------------------------------------------- operators
# Each takes (text, masked, code_end, stmt_start) and returns the mutated line or None.


def _membership_in_starts(code: str) -> set[int]:
    """Start offsets of `in` keywords that are membership tests (not the `in` of a `for` clause)."""
    pending = 0
    found: set[int] = set()
    for m in _FOR_IN_RE.finditer(code):
        if m.group(0) == "for":
            pending += 1
        elif re.search(r"\bnot\s*$", code[: m.start()]) or pending == 0:
            found.add(m.start())
        else:
            pending -= 1
    return found


def _op_cmp_flip(text: str, masked: str, code_end: int, stmt_start: bool) -> str | None:
    code = masked[:code_end]
    membership = _membership_in_starts(code)
    for m in _CMP_RE.finditer(code):
        tok = m.group(0)
        if tok not in _CMP_SWAP or (tok == " in " and m.start() + 1 not in membership):
            continue
        return text[: m.start()] + _CMP_SWAP[tok] + text[m.end() :]
    return None


def _op_bool_flip(text: str, masked: str, code_end: int, stmt_start: bool) -> str | None:
    m = _BOOL_RE.search(masked[:code_end])
    return None if m is None else text[: m.start()] + _BOOL_SWAP[m.group(0)] + text[m.end() :]


def _op_negate_cond(text: str, masked: str, code_end: int, stmt_start: bool) -> str | None:
    m = _COND_RE.match(masked[:code_end])
    if not stmt_start or m is None or _brackets(m.group(1)) != (0, 0):
        return None
    s, e = m.span(1)
    return text[:s] + "not (" + text[s:e] + ")" + text[e:]


def _op_const_tweak(text: str, masked: str, code_end: int, stmt_start: bool) -> str | None:
    m = _INT_RE.search(masked[:code_end])
    return None if m is None else text[: m.start()] + str(int(m.group(0)) + 1) + text[m.end() :]


def _op_return_none(text: str, masked: str, code_end: int, stmt_start: bool) -> str | None:
    code = masked[:code_end]
    m = _RETURN_RE.match(code)
    if not stmt_start or m is None or m.group(2) == "None":
        return None
    return text[: len(m.group(1))] + "return None" + text[len(code.rstrip()) :]


def _op_drop_raise(text: str, masked: str, code_end: int, stmt_start: bool) -> str | None:
    code = masked[:code_end]
    m = _RAISE_RE.match(code)
    if not stmt_start or m is None:
        return None
    return text[: len(m.group(1))] + "pass" + text[len(code.rstrip()) :]


def _op_arith_flip(text: str, masked: str, code_end: int, stmt_start: bool) -> str | None:
    m = _ARITH_RE.search(masked[:code_end])
    return None if m is None else text[: m.start()] + _ARITH_SWAP[m.group(0)] + text[m.end() :]


def _op_drop_stmt(text: str, masked: str, code_end: int, stmt_start: bool) -> str | None:
    """Statement deletion: a complete one-line simple statement (a call, an assignment, an append) becomes `pass`.
    Without it, a patch made only of calls and assignments yields no mutants at all."""
    code = masked[:code_end].rstrip()
    if not stmt_start or not code.strip() or code.endswith((":", "\\", ",")) or _brackets(code) != (0, 0):
        return None
    if _KEEP_STMT_RE.match(code) or (_ANNOTATION_RE.match(code) and "=" not in code):
        return None  # control flow, or a bare annotation (deleting it changes nothing at run time)
    indent = len(code) - len(code.lstrip())
    return text[:indent] + "pass" + text[len(code):]


_OPS: dict[str, Callable[[str, str, int, bool], str | None]] = {
    "cmp_flip": _op_cmp_flip,
    "bool_flip": _op_bool_flip,
    "negate_cond": _op_negate_cond,
    "const_tweak": _op_const_tweak,
    "return_none": _op_return_none,
    "drop_raise": _op_drop_raise,
    "arith_flip": _op_arith_flip,
    "drop_stmt": _op_drop_stmt,
}


def _mutations(added: _Added) -> list[_Candidate]:
    """Every applicable (line, operator) mutation, skipping no-ops and bracket-breaking rewrites."""
    masked, code_end, _, _ = _scan(added.text, None)
    before = _brackets(masked[:code_end])
    out: list[_Candidate] = []
    for op in OPERATORS:
        new = _OPS[op](added.text, masked, code_end, added.stmt_start)
        if new is None or new == added.text:
            continue
        new_masked, new_end, new_state, new_hit = _scan(new, None)
        if new_state is not None or new_hit or _brackets(new_masked[:new_end]) != before:
            continue
        out.append(_Candidate(op, added, new))
    return out


# ---------------------------------------------------------------- selection


def _round_robin(pool: list[_Candidate], max_mutants: int) -> list[_Candidate]:
    """Operators take turns in OPERATORS order; each turn prefers an unused line, then a less-used file."""
    queues = {op: [c for c in pool if c.operator == op] for op in OPERATORS}
    line_uses: dict[int, int] = {}
    file_uses: dict[str, int] = {}
    chosen: list[_Candidate] = []
    while len(chosen) < max_mutants and any(queues.values()):
        for op in OPERATORS:
            queue = queues[op]
            if not queue or len(chosen) >= max_mutants:
                continue
            pick = min(queue, key=lambda c: (line_uses.get(c.added.index, 0), file_uses.get(c.added.file, 0), c.added.index))
            queue.remove(pick)
            chosen.append(pick)
            line_uses[pick.added.index] = line_uses.get(pick.added.index, 0) + 1
            file_uses[pick.added.file] = file_uses.get(pick.added.file, 0) + 1
    return chosen


def generate_mutants(patch: str, max_mutants: int = 12, skip: Callable[[str, str], bool] | None = None,
                     code_rows: dict[str, set[int]] | None = None) -> list[Mutant]:
    """Deterministic mutants of the patch's added Python lines, at most `max_mutants`, ids m01.. in patch order.

    `code_rows` (file -> rows of the patched file that hold code) decides exactly which added lines are code;
    `skip(file, stripped_line)` can exclude more lines. Both act before the round-robin choice, so every slot goes
    to a mutant a test could detect.
    """
    if max_mutants <= 0:
        return []
    lines = patch.split("\n")
    pool = [c for added in _added_lines(lines, code_rows) if added.mutable
            and not (skip is not None and skip(added.file, added.text.strip())) for c in _mutations(added)]
    chosen = sorted(_round_robin(pool, max_mutants), key=lambda c: (c.added.index, OPERATORS.index(c.operator)))
    mutants: list[Mutant] = []
    for n, c in enumerate(chosen, start=1):
        new_lines = list(lines)
        new_lines[c.added.index] = "+" + c.mutated + c.added.eol
        mutants.append(
            Mutant(
                id=f"m{n:02d}",
                operator=c.operator,
                file=c.added.file,
                line_in_patch=c.added.index + 1,
                original=c.added.text,
                mutated=c.mutated,
                patch="\n".join(new_lines),
            )
        )
    return mutants


# ---------------------------------------------------------------- scoring


def run_mutants(mutants: list[Mutant], runner: Callable[[Mutant], str]) -> MutationReport:
    """Run each mutant through `runner` ("killed" | "survived" | "invalid") and compute the kill rate."""
    results: list[dict[str, Any]] = []
    for m in mutants:
        outcome = runner(m)
        if outcome not in OUTCOMES:
            raise ValueError(f"runner returned {outcome!r} for {m.id}; expected one of {OUTCOMES}")
        results.append(
            {
                "id": m.id,
                "operator": m.operator,
                "file": m.file,
                "line_in_patch": m.line_in_patch,
                "original": m.original.strip(),
                "mutated": m.mutated.strip(),
                "outcome": outcome,
            }
        )
    killed = sum(r["outcome"] == "killed" for r in results)
    survived = sum(r["outcome"] == "survived" for r in results)
    invalid = sum(r["outcome"] == "invalid" for r in results)
    valid = killed + survived
    return MutationReport(
        total=len(results),
        killed=killed,
        survived=survived,
        invalid=invalid,
        kill_rate=killed / valid if valid else 0.0,
        results=results,
    )


def survivor_critique(report: MutationReport, limit: int = 5) -> str:
    """Plain-text feedback for the test writer listing surviving mutants; empty string when none survived."""
    survivors = [r for r in report.results if r["outcome"] == "survived"]
    if not survivors:
        return ""
    valid = report.killed + report.survived
    lines = [
        f"{len(survivors)} of {valid} valid mutants of the reference patch survived "
        f"(kill rate {report.kill_rate:.0%}). Each is a deliberate bug the feature tests missed. "
        "Strengthen the tests so each one makes at least one test fail, asserting only behaviour the instruction "
        "specifies:"
    ]
    for r in survivors[: max(limit, 0)]:
        lines.append(
            f"- In {r['file']}, changing `{r['original']}` to `{r['mutated']}` was not detected by any feature test."
        )
    hidden = len(survivors) - max(limit, 0)
    if hidden > 0:
        lines.append(f"- ... and {hidden} more surviving mutant{'s' if hidden != 1 else ''}.")
    return "\n".join(lines)
