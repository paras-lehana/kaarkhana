"""P3 statement writer with G2 (leak gate), P4 test writer (sees the statement only) and G8 (fairness judge).

Responsibility: produce instruction.md and the hidden feature tests, and audit that the tests are fair.
Boundary: model calls through LLM; no Docker.
"""

from __future__ import annotations

import ast
import re
import time

from kaarkhana.adapters.base import RepoAdapter
from kaarkhana.llm import LLM, extract_block, extract_json
from kaarkhana.models import Candidate, GateResult
from kaarkhana.prompting import render
from kaarkhana.repo import RepoMirror

_REQ = re.compile(r"^\s*(?:\d+[.)]\s*)?(?:[-*]\s*)?\**\s*(R\d+)\b", re.MULTILINE)
_NUMBERED = re.compile(r"^(\s*)(\d+)[.)]\s+(?!\**\s*R\d+\b)(.*)$")


def normalize_requirements(md: str) -> str:
    """Give every requirement a stable id: `1. R1: text` -> `R1: text`, and a plain `3. text` list -> `R3. text`.
    Deterministic text rewriting (no model call), applied only inside the Requirements section."""
    m = re.search(r"^## Requirements\s*$(.*?)(?=^## |\Z)", md, re.MULTILINE | re.DOTALL | re.IGNORECASE)
    if not m:
        return md
    body = []
    for line in m.group(1).split("\n"):
        line = re.sub(r"^(\s*)\d+[.)]\s+(\**\s*R\d+\b)", r"\1\2", line)
        n = _NUMBERED.match(line)
        if n:
            line = f"{n.group(1)}R{n.group(2)}. {n.group(3)}"
        body.append(line)
    return md[:m.start(1)] + "\n".join(body) + md[m.end(1):]
_COVERS = re.compile(r"#\s*covers:\s*([R\d,\s]+)", re.IGNORECASE)
LEAK_PATTERNS = ("hidden test", "pytest", "test_kk_", "<<<<<<<", "+++ ", "--- a/", "fail_to_pass", "pass_to_pass",
                 "grading", "solution.patch")
SECTIONS = ("## Context", "## Requirements", "## Public API", "## Examples", "## Out of scope")


def requirement_ids(instruction: str) -> list[str]:
    seen: list[str] = []
    for rid in _REQ.findall(instruction):
        if rid not in seen:
            seen.append(rid)
    return seen


def _context(mirror: RepoMirror, cand: Candidate, budget: int = 60000) -> str:
    files = [f for f in cand.files_likely if f in set(mirror.files())][:3]
    parts, used = [], 0
    for path in files:
        body = mirror.show(path)[: max(0, budget - used)]
        used += len(body)
        parts.append(f"### {path}\n```python\n{body}\n```")
    return "\n\n".join(parts) or "(no existing files named)"


def write_spec(llm: LLM, adapter: RepoAdapter, mirror: RepoMirror, cand: Candidate, critique: str = "") -> str:
    card = "\n".join([f"Title: {cand.title}", f"Summary: {cand.summary}", f"Public API: {', '.join(cand.public_api)}",
                      "Acceptance rules:", *[f"- {a}" for a in cand.acceptance]])
    if critique:
        card += f"\n\nA previous draft was rejected for this reason; fix it:\n{critique}"
    prompt = render("spec", repo=adapter.spec.slug, base_ref=adapter.spec.base_ref, candidate=card,
                    context=_context(mirror, cand))
    reply = llm.chat("spec", [{"role": "user", "content": prompt}], temperature=0.3)
    return normalize_requirements(extract_block(reply.text, "markdown"))


_HEDGE = re.compile(r"\?|\b(wait|let's|let us|hmm|actually|maybe|perhaps|tbd|not sure)\b|"
                    r"\bor (raises?|returns?|repeats?)\b", re.IGNORECASE)
_QUOTED = re.compile(r"`[^`]*`|\"[^\"]*\"")  # quoted output such as "Proceed? [y/N]" is not hedging


def _section(md: str, heading: str) -> str:
    m = re.search(rf"^{re.escape(heading)}\s*$(.*?)(?=^## |\Z)", md, re.MULTILINE | re.DOTALL | re.IGNORECASE)
    return m.group(1) if m else ""


def undecided_requirements(instruction: str) -> list[str]:
    """Requirements that think aloud, ask questions or leave a choice open ("returns None or raises ..."):
    an agent cannot implement them and a test cannot check them fairly. Returns the offending ids + reason."""
    out = []
    for line in _section(instruction, "## Requirements").splitlines():
        m = _REQ.match(line)
        if not m:
            continue
        hedge = _HEDGE.search(_QUOTED.sub("", line))
        if hedge:
            out.append(f"{m.group(1)} is undecided ({hedge.group(0).strip()!r})")
        elif len(line.split()) > 90:
            out.append(f"{m.group(1)} is too long to be one testable behaviour ({len(line.split())} words)")
    return out


def leak_gate(instruction: str) -> GateResult:
    """G2: the statement is complete, structured, decided, and gives away neither tests nor the solution."""
    lower = instruction.lower()
    leaks = [p for p in LEAK_PATTERNS if p.lower() in lower]
    missing = [s for s in SECTIONS if s.lower() not in lower]
    reqs = requirement_ids(instruction)
    words = len(instruction.split())
    problems = []
    if leaks:
        problems.append(f"mentions {leaks}")
    if missing:
        problems.append(f"missing sections {missing}")
    undecided = undecided_requirements(instruction)
    if undecided:
        problems.append("requirements must each state ONE decided behaviour: " + "; ".join(undecided))
    if len(reqs) < 3:
        problems.append("fewer than 3 numbered requirements R1..Rn")
    if words > 1100:
        problems.append(f"too long ({words} words)")
    return GateResult("G2_statement", not problems,
                      {"requirements": reqs, "words": words, "problems": problems})


def write_tests(llm: LLM, adapter: RepoAdapter, mirror: RepoMirror, instruction: str, critique: str = "") -> str:
    note = f"\n## Fix these problems from the previous version\n{critique}\n" if critique else ""
    prompt = render("tests", repo=adapter.spec.slug, base_ref=adapter.spec.base_ref, instruction=instruction,
                    conventions=adapter.conventions(mirror.show), critique=note)
    reply = llm.chat("tests", [{"role": "user", "content": prompt}], temperature=0.2)
    return extract_block(reply.text, "python")


def add_tests(llm: LLM, adapter: RepoAdapter, instruction: str, tests: str, survivors: str) -> str:
    """Survivor-driven augmentation (G7 loop): new test functions only, appended to the existing file."""
    prompt = render("augment", repo=adapter.spec.slug, base_ref=adapter.spec.base_ref, instruction=instruction,
                    tests=tests, survivors=survivors)
    reply = llm.chat("augment", [{"role": "user", "content": prompt}], temperature=0.2)
    return merge_tests(tests, extract_block(reply.text, "python"))


def _defs(tree: ast.Module) -> set[str]:
    return {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}


def merge_tests(existing: str, addition: str) -> str:
    """Append new top-level imports and test functions; anything that would shadow an existing name is dropped."""
    try:
        old, new = ast.parse(existing), ast.parse(addition)
    except SyntaxError:
        return existing
    taken = _defs(old)
    lines = addition.splitlines()
    imports, funcs = [], []
    have = {ast.get_source_segment(existing, n) for n in old.body if isinstance(n, (ast.Import, ast.ImportFrom))}
    for node in new.body:
        seg = ast.get_source_segment(addition, node) or ""
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if seg not in have:
                imports.append(seg)
        elif isinstance(node, ast.FunctionDef) and node.name.startswith("test_") and node.name not in taken:
            start = min([d.lineno for d in node.decorator_list] + [node.lineno])
            if start >= 2 and lines[start - 2].lstrip().startswith("# covers:"):
                start -= 1
            funcs.append("\n".join(lines[start - 1:node.end_lineno]))
            taken.add(node.name)
    if not funcs:
        return existing
    head = ("\n".join(imports) + "\n\n") if imports else ""
    return existing.rstrip("\n") + "\n\n\n" + head + "\n\n\n".join(funcs) + "\n"


def drop_tests(code: str, names: set[str]) -> str:
    """Remove the named top-level test functions (with their decorators and `# covers:` line)."""
    tree = ast.parse(code)
    lines = code.splitlines()
    cut: set[int] = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            start = min([d.lineno for d in node.decorator_list] + [node.lineno])
            if start >= 2 and lines[start - 2].lstrip().startswith("# covers:"):
                start -= 1
            cut.update(range(start, node.end_lineno + 1))
    kept = [ln for i, ln in enumerate(lines, 1) if i not in cut]
    return "\n".join(kept).rstrip("\n") + "\n"


def test_shape(code: str, instruction: str) -> list[str]:
    """Static checks before anything runs: parses, enough tests, every test tagged, every requirement covered."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [f"the file does not parse: {exc}"]
    tests = [n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
    problems = []
    if len(tests) < 4:
        problems.append(f"only {len(tests)} test functions; write 6-12")
    covered = {r.strip() for grp in _COVERS.findall(code) for r in grp.split(",") if r.strip()}
    reqs = set(requirement_ids(instruction))
    if reqs - covered:
        problems.append(f"requirements never covered: {sorted(reqs - covered)}")
    if covered - reqs:
        problems.append(f"`# covers:` names unknown requirement ids {sorted(covered - reqs)}")
    return problems


def align_gate(llm: LLM, instruction: str, tests: str) -> tuple[GateResult, str]:
    """G8: checklist judge (per test and per requirement, never a 0-100 score). Returns the gate and a critique."""
    t0 = time.time()
    prompt = render("align", instruction=instruction, tests=tests)
    reply = llm.chat("align", [{"role": "user", "content": prompt}], temperature=0.0)
    try:
        verdict = extract_json(reply.text)
    except ValueError:
        return GateResult("G8_fairness", False, {"error": "judge reply had no JSON"}), "Judge reply unreadable."
    if isinstance(verdict, list):  # some replies are the bare list of per-test rows
        verdict = {"tests": verdict}
    if not isinstance(verdict, dict):
        verdict = {}
    rows = [r for r in verdict.get("tests", []) if isinstance(r, dict)]
    bad = [r for r in rows if str(r.get("verdict", "")).lower() != "aligned"]
    uncovered = [r.get("id") for r in verdict.get("requirements", []) if isinstance(r, dict) and not r.get("covered")]
    passed = bool(rows) and not bad and not uncovered
    critique = ""
    if not passed:
        lines = [f"- {r.get('name')}: {r.get('verdict')} - {r.get('reason')}" for r in bad]
        if uncovered:
            lines.append(f"- requirements with no aligned test: {uncovered}")
        critique = "\n".join(lines) + ("\n" + str(verdict.get("fix", "")) if verdict.get("fix") else "")
    details = {"tests": rows, "uncovered": uncovered, "judge_model": reply.model}
    return GateResult("G8_fairness", passed, details, round(time.time() - t0, 2)), critique
