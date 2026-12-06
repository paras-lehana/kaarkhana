"""The factory line for one task: statement -> tests -> implementation -> gates, with bounded critique loops.

Responsibility: run stages P3-P5 and gates G2-G8 for a candidate; every version and critique goes to draft.history.
Boundary: no packaging and no Harbor (cli.py runs P6 and G9 for the tasks that pass here).
"""

from __future__ import annotations

import ast
import io
import re
import time
import tokenize
import traceback
from dataclasses import dataclass
from pathlib import Path

from kaarkhana.adapters.base import RepoAdapter
from kaarkhana.llm import LLM
from kaarkhana.models import Candidate, GateResult, TaskDraft
from kaarkhana.repo import RepoMirror
from kaarkhana.stages import author
from kaarkhana.stages.implement import implement
from kaarkhana.stages.mutate import generate_mutants, run_mutants, survivor_critique
from kaarkhana.workbench import Workbench

MIN_F2P = 3
KILL_RATE = 0.6


class Reject(Exception):
    """A gate failed and its retries are exhausted."""


@dataclass
class Line:
    adapter: RepoAdapter
    mirror: RepoMirror
    llm: LLM
    image: str
    work_root: Path
    p2p: set[str]


def _feature_ids(results: dict[str, str], test_path: str) -> list[str]:
    return sorted(t for t in results if t.startswith(test_path + "::"))


def build_task(line: Line, cand: Candidate) -> TaskDraft:
    spec = line.adapter.spec
    draft = TaskDraft(slug=cand.id, candidate=cand, test_path=spec.feature_test_path(cand.id), repo_key=spec.key)
    wb = Workbench(line.adapter, line.image, line.work_root / cand.id)
    t0 = time.time()
    try:
        _statement(line, draft)
        _tests_until_fair(line, draft, wb, critique="")
        _implement_with_repair(line, draft, wb)
        _mutation(line, draft, wb)
        _stability(line, draft, wb)  # last, so it covers the final test file (after any G7 augmentation)
        draft.status = "passed"
    except Reject as exc:
        draft.status = "rejected"
        draft.log("factory", "rejected", reason=str(exc))
    except Exception as exc:  # noqa: BLE001 - one task's crash must not stop the line; it is logged as evidence
        draft.status = "rejected"
        frame = traceback.extract_tb(exc.__traceback__)[-1]
        draft.log("factory", "crashed", reason=f"{type(exc).__name__}: {exc} "
                                               f"(at {Path(frame.filename).name}:{frame.lineno} {frame.name})")
    finally:
        wb.close()
        draft.log("factory", "done", status=draft.status, seconds=round(time.time() - t0, 1))
    return draft


# -- P3 + G2 ------------------------------------------------------------------------------------------------
def _statement(line: Line, draft: TaskDraft) -> None:
    critique = ""
    for attempt in range(1, 3):
        text = author.write_spec(line.llm, line.adapter, line.mirror, draft.candidate, critique)
        gate = author.leak_gate(text)
        draft.log("statement", "draft", attempt=attempt, passed=gate.passed, problems=gate.details["problems"])
        if gate.passed:
            draft.instruction_md, draft.gates[gate.name] = text, gate
            return
        critique = "; ".join(gate.details["problems"])
    draft.gates[gate.name] = gate  # the failed gate is evidence too
    raise Reject(f"G2 statement: {critique}")


# -- P4 + G8 + G3 -------------------------------------------------------------------------------------------
def _tests_until_fair(line: Line, draft: TaskDraft, wb: Workbench, critique: str) -> None:
    """Write tests from the statement only; loop until they are well-formed, fair (G8) and fail at base (G3)."""
    last: dict[str, GateResult] = {}
    for attempt in range(1, 4):
        code = author.write_tests(line.llm, line.adapter, line.mirror, draft.instruction_md, critique)
        shape = author.test_shape(code, draft.instruction_md)
        if shape:
            critique = "\n".join(f"- {p}" for p in shape)
            draft.log("tests", "shape_rejected", attempt=attempt, problems=shape)
            continue
        fair, fair_critique = author.align_gate(line.llm, draft.instruction_md, code)
        draft.log("tests", "fairness", attempt=attempt, passed=fair.passed, critique=fair_critique[:1500])
        last = {fair.name: fair}
        if not fair.passed:
            critique = fair_critique
            continue
        base = _fail_at_base(wb, draft.test_path, code)
        draft.log("tests", "fail_at_base", attempt=attempt, **base.details)
        last[base.name] = base
        if not base.passed:
            critique = base.details["critique"]
            continue
        draft.test_code, draft.f2p = code, base.details["f2p"]
        draft.gates[fair.name], draft.gates[base.name] = fair, base
        return
    draft.gates.update(last)  # the last failing G8 / G3 result is kept as evidence
    raise Reject(f"tests never became fair and failing at base: {critique[:300]}")


def _fail_at_base(wb: Workbench, test_path: str, code: str) -> GateResult:
    t0 = time.time()
    wb.reset()
    wb.put(test_path, code)
    res, tail = wb.run_tests([test_path])
    ids = _feature_ids(res, test_path)
    coll = [t for t, o in res.items() if o == "collection_error"]
    passing = [t for t in ids if res[t] == "passed"]
    f2p = [t for t in ids if res[t] in ("failed", "error")]
    critique = ""
    if coll or not ids:
        critique = ("The test module fails at import time before the feature exists. Access new names inside each "
                    "test function, never at module level.\n" + tail[-1200:])
    elif len(f2p) < MIN_F2P:
        critique = (f"Only {len(f2p)} tests fail before the feature exists; these pass on the unchanged code and so "
                    f"test nothing new: {passing}. Every test must exercise the new behaviour.")
    details = {"f2p": f2p, "passing_at_base": passing, "collection_errors": coll, "critique": critique}
    return GateResult("G3_fail_at_base", not critique, details, round(time.time() - t0, 2))


# -- P5 + G4 + G5 -------------------------------------------------------------------------------------------
def _implement_with_repair(line: Line, draft: TaskDraft, wb: Workbench) -> None:
    files = list(draft.candidate.files_likely)
    previous = ""
    for attempt in range(1, 3):
        result = implement(line.llm, wb, line.adapter, draft.instruction_md, files, draft.test_path, draft.test_code,
                           draft.f2p, line.p2p, start_patch=previous)
        previous = result.patch
        draft.log("implement", "result", attempt=attempt, passed=result.passed, rounds=result.rounds,
                  failing=result.failing, log=result.log)
        if result.passed:
            draft.patch = result.patch
            draft.gates["G4_pass_with_patch"] = GateResult("G4_pass_with_patch", True,
                                                           {"f2p": len(draft.f2p), "rounds": result.rounds})
            draft.gates["G5_no_regression"] = GateResult("G5_no_regression", True, {"p2p": len(line.p2p)})
            return
        if attempt == 2:
            break
        # Adjudication: an implementation written from the statement fails some tests. Ask the test writer to
        # re-check those tests against the statement (fix or drop unfair ones), then implement again.
        critique = ("An implementation written from the statement still fails these tests: "
                    f"{result.failing}. Re-read the statement. If a failing test asserts something the statement "
                    "does not specify, or reads it in a way a reasonable implementer would not, fix or remove that "
                    "test. Keep correct tests unchanged.")
        _tests_until_fair(line, draft, wb, critique)
    broken = (result.log[-1].get("p2p_broken") or []) if result.log else []
    draft.gates["G4_pass_with_patch"] = GateResult("G4_pass_with_patch", not result.failing,
                                                   {"failing": result.failing, "rounds": result.rounds})
    if not result.failing and broken:
        draft.gates["G5_no_regression"] = GateResult("G5_no_regression", False, {"broken": broken})
    unapplied = (result.log[-1].get("apply_problems") or []) if result.log else []
    if result.failing:
        detail = f"still failing {[t.split('::')[-1] for t in result.failing][:4]}"
    elif broken:
        detail = f"the feature tests pass but existing tests broke: {broken[:3]}"
    else:  # the feature tests pass, but the last round's edits did not apply cleanly
        detail = f"the last edits did not apply: {'; '.join(unapplied)[:200]}"
    raise Reject(f"G4/G5: no implementation passed all feature tests without regressions; {detail}")


# -- G6 -----------------------------------------------------------------------------------------------------
def _stability(line: Line, draft: TaskDraft, wb: Workbench, repeats: int = 2) -> None:
    t0 = time.time()
    runs = []
    for _ in range(repeats):
        wb.reset()
        wb.put(draft.test_path, draft.test_code)
        base, _ = wb.run_tests([draft.test_path])
        ok_base = all(base.get(t) in ("failed", "error") for t in draft.f2p)
        applied, _ = wb.apply(draft.patch)
        full, _ = wb.run_tests()
        ok_f2p = applied and all(full.get(t) == "passed" for t in draft.f2p)
        ok_p2p = applied and all(full.get(t) == "passed" for t in line.p2p)
        runs.append({"base_all_fail": ok_base, "patched_f2p_pass": ok_f2p, "patched_p2p_pass": ok_p2p})
    passed = all(all(r.values()) for r in runs)
    draft.gates["G6_stability"] = GateResult("G6_stability", passed, {"repeats": runs}, round(time.time() - t0, 2))
    if not passed:
        raise Reject(f"G6 stability: outcomes changed between repeats {runs}")


# -- G7 -----------------------------------------------------------------------------------------------------
_TOUCHED = re.compile(r"^\+\+\+ b/(\S+)", re.MULTILINE)


def _mutant_runner(wb: Workbench, draft: TaskDraft):
    def run(mutant) -> str:
        wb.reset()
        ok, _ = wb.apply(mutant.patch, "mutant.patch")
        if not ok:
            return "invalid"
        files = " ".join(p for p in _TOUCHED.findall(mutant.patch) if p.endswith(".py"))
        if files and wb.sh(f"cd /repo && python -m py_compile {files}")[0] != 0:
            return "invalid"
        wb.put(draft.test_path, draft.test_code)
        res, _ = wb.run_tests([draft.test_path])
        return "killed" if any(res.get(t) != "passed" for t in draft.f2p) else "survived"
    return run


def _non_code_lines(wb: Workbench, patch: str) -> dict[str, set[str]]:
    """Per touched .py file (patched), the stripped text of lines that hold no code: docstring and other
    multi-line string interiors, string-only lines and comments. A mutant there can never be detected."""
    wb.reset()
    ok, _ = wb.apply(patch)
    out: dict[str, set[str]] = {}
    for path in (p for p in _TOUCHED.findall(patch) if p.endswith(".py")):
        if not ok:
            break
        try:
            src = wb.read(path)
        except FileNotFoundError:
            continue
        try:  # a row is code when it holds a NAME, NUMBER or OP token; docstring interiors and comments hold none
            code_rows = {tok.start[0] for tok in tokenize.generate_tokens(io.StringIO(src).readline)
                         if tok.type in (tokenize.NAME, tokenize.NUMBER, tokenize.OP)}
        except (tokenize.TokenError, SyntaxError):
            continue
        rows = {i: ln.strip() for i, ln in enumerate(src.splitlines(), 1) if ln.strip()}
        code_texts = {rows[r] for r in code_rows if r in rows}
        out[path] = {text for r, text in rows.items() if r not in code_rows} - code_texts  # ambiguous text stays
    return out


def _mutation(line: Line, draft: TaskDraft, wb: Workbench) -> None:
    """G7 with one survivor-driven augmentation round: surviving mutants become requests for missing tests
    (sauda build-loop lesson); each added test must fail at base, pass with the patch, and keep G8 fair."""
    non_code = _non_code_lines(wb, draft.patch)
    mutants = generate_mutants(draft.patch, max_mutants=12, skip=lambda f, text: text in non_code.get(f, set()))
    skipped = sorted({m.original.strip() for m in generate_mutants(draft.patch, max_mutants=200)
                      if m.original.strip() in non_code.get(m.file, set())})
    for attempt in range(1, 3):
        t0 = time.time()
        report = run_mutants(mutants, _mutant_runner(wb, draft))
        valid = report.killed + report.survived
        passed = valid == 0 or report.kill_rate >= KILL_RATE
        details = {**report.to_dict(), "skipped_non_code": skipped[:20], "threshold": KILL_RATE}
        draft.gates["G7_mutation"] = GateResult("G7_mutation", passed, details, round(time.time() - t0, 2))
        draft.log("mutation", "report", attempt=attempt, kill_rate=report.kill_rate, killed=report.killed,
                  survived=report.survived, invalid=report.invalid, skipped_non_code=len(skipped))
        if passed or attempt == 2 or not _augment(line, draft, wb, survivor_critique(report)):
            break
    if not draft.gates["G7_mutation"].passed:
        raise Reject(f"G7 mutation: kill rate {draft.gates['G7_mutation'].details.get('kill_rate'):.2f} < {KILL_RATE}")


def _test_names(code: str) -> set[str]:
    try:
        return {n.name for n in ast.parse(code).body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")}
    except SyntaxError:
        return set()


def _augment(line: Line, draft: TaskDraft, wb: Workbench, survivors: str) -> bool:
    merged = author.add_tests(line.llm, line.adapter, draft.instruction_md, draft.test_code, survivors)
    added = _test_names(merged) - _test_names(draft.test_code)
    if not added:
        draft.log("mutation", "augment", added=[], note="no usable new tests")
        return False
    ids = {n: f"{draft.test_path}::{n}" for n in added}
    wb.reset()
    wb.put(draft.test_path, merged)
    base, _ = wb.run_tests([draft.test_path])
    wb.reset()
    ok, _ = wb.apply(draft.patch)
    wb.put(draft.test_path, merged)
    patched, _ = wb.run_tests([draft.test_path])
    keep = {n for n in added if ok and base.get(ids[n]) in ("failed", "error") and patched.get(ids[n]) == "passed"}
    candidate = author.drop_tests(merged, added - keep) if keep else draft.test_code
    if not keep:
        draft.log("mutation", "augment", added=sorted(added), kept=[], note="none failed at base and passed with patch")
        return False
    fair, critique = author.align_gate(line.llm, draft.instruction_md, candidate)
    draft.log("mutation", "augment", added=sorted(added), kept=sorted(keep), fair=fair.passed, critique=critique[:800])
    if not fair.passed:
        return False
    still = all(patched.get(t) == "passed" for t in draft.f2p)
    if not still:
        return False
    draft.test_code = candidate
    draft.f2p = sorted(set(draft.f2p) | {ids[n] for n in keep})
    draft.gates[fair.name] = fair
    return True
