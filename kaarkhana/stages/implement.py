"""P5: write the reference implementation with a test-feedback loop (the loop is the guard: a patch ships only
when the feature tests pass and no regression test breaks).

Responsibility: turn a statement into a source-only patch, inside the workbench container.
Boundary: model calls through LLM; file and test access through Workbench.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

from kaarkhana.adapters.base import RepoAdapter
from kaarkhana.llm import LLM
from kaarkhana.prompting import render
from kaarkhana.workbench import Workbench

_TOUCHED = re.compile(r"^\+\+\+ b/(\S+)", re.MULTILINE)
_BLOCK = re.compile(r"^(?P<path>[^\n<>=]+?)\s*\n<<<<<<< SEARCH\n(?P<search>.*?)\n?=======\n(?P<replace>.*?)\n?>>>>>>> REPLACE",
                    re.DOTALL | re.MULTILINE)


@dataclass
class Edit:
    path: str
    search: str
    replace: str


@dataclass
class ImplResult:
    patch: str = ""
    passed: bool = False
    rounds: int = 0
    log: list[dict] = field(default_factory=list)
    failing: list[str] = field(default_factory=list)


def parse_edits(text: str) -> list[Edit]:
    edits = []
    for m in _BLOCK.finditer(text):
        path = m.group("path").strip().strip("`").strip()
        path = path.split()[-1] if path else path
        edits.append(Edit(path, m.group("search"), m.group("replace")))
    return edits


def _apply_one(current: str | None, edit: Edit) -> str:
    if not edit.search.strip():
        return (current + "\n" if current else "") + edit.replace + "\n"
    if current is None:
        raise ValueError(f"{edit.path} does not exist; use an empty SEARCH to create it")
    if edit.search in current:
        return current.replace(edit.search, edit.replace, 1)
    # tolerate trailing-whitespace differences only
    norm = "\n".join(line.rstrip() for line in current.splitlines())
    s_norm = "\n".join(line.rstrip() for line in edit.search.splitlines())
    if s_norm in norm:
        return norm.replace(s_norm, edit.replace, 1) + ("\n" if current.endswith("\n") else "")
    raise ValueError(f"SEARCH block for {edit.path} does not match the current file (starts with "
                     f"{edit.search.strip().splitlines()[0][:80]!r})")


def apply_edits(wb: Workbench, adapter: RepoAdapter, edits: list[Edit]) -> list[str]:
    """Apply edits in the container; return a list of problems (empty when all applied)."""
    problems = []
    for edit in edits:
        if not edit.path.startswith(adapter.editable_prefixes):
            problems.append(f"{edit.path}: not an editable path (allowed: {adapter.editable_prefixes})")
            continue
        try:
            current = wb.read(edit.path)
        except FileNotFoundError:
            current = None
        try:
            wb.put(edit.path, _apply_one(current, edit))
        except ValueError as exc:
            problems.append(str(exc))
    return problems


def _files_block(wb: Workbench, paths: list[str]) -> str:
    parts = []
    for path in paths:
        try:
            parts.append(f"### {path}\n```python\n{wb.read(path)}\n```")
        except FileNotFoundError:
            parts.append(f"### {path}\n(does not exist yet)")
    return "\n\n".join(parts)


def failing_test_source(test_code: str, failing: list[str]) -> str:
    """The source of the failing test functions only (with module imports), for late repair rounds."""
    try:
        tree = ast.parse(test_code)
    except SyntaxError:
        return ""
    names = {t.split("::")[-1].split("[")[0] for t in failing}
    lines = test_code.splitlines()
    parts = [ast.get_source_segment(test_code, n) or "" for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            start = min([d.lineno for d in node.decorator_list] + [node.lineno])
            parts.append("\n".join(lines[start - 1:node.end_lineno]))
    return "\n".join(parts)


def implement(llm: LLM, wb: Workbench, adapter: RepoAdapter, instruction: str, files: list[str], test_path: str,
              test_code: str, f2p: list[str], p2p: set[str], max_rounds: int = 4, start_patch: str = "",
              show_tests_from: int = 3) -> ImplResult:
    """Edit -> run feature tests -> feed failures back, until F2P all pass and no P2P test breaks.

    Rounds before `show_tests_from` see only the statement and the pytest failure output; later rounds also see the
    source of the still-failing tests (what a developer would read). `start_patch` continues from an earlier attempt.
    """
    res = ImplResult()
    wb.reset()
    paths = sorted({p for p in files if p.startswith(adapter.editable_prefixes)} | {"src/click/__init__.py"})
    feedback = ""
    if start_patch:
        ok, _ = wb.apply(start_patch, "start.patch")
        if ok:
            paths = sorted(set(paths) | set(_TOUCHED.findall(start_patch)))
            feedback = ("\n## An earlier implementation is already applied (the files above show it). The acceptance "
                        "checks changed since; adjust it.\n")
    for rnd in range(1, max_rounds + 1):
        res.rounds = rnd
        prompt = render("implement", repo=adapter.spec.slug, base_ref=adapter.spec.base_ref,
                        instruction=instruction, files=_files_block(wb, paths), feedback=feedback)
        reply = llm.chat("implement", [{"role": "user", "content": prompt}], temperature=0.1)
        edits = parse_edits(reply.text)
        problems = apply_edits(wb, adapter, edits) if edits else ["no edit blocks found in the reply"]
        paths = sorted(set(paths) | {e.path for e in edits if e.path.startswith(adapter.editable_prefixes)})
        wb.put(test_path, test_code)
        feat, tail = wb.run_tests([test_path])
        failing = [t for t in f2p if feat.get(t) != "passed"]
        entry = {"round": rnd, "model": reply.model, "edits": len(edits), "apply_problems": problems,
                 "f2p_failing": failing}
        # The container's files are what ships (wb.diff), so they are what gets judged: once every feature test
        # passes, a block that did not apply (or a reply with no blocks) does not matter; the full suite decides.
        if not failing:
            full, full_tail = wb.run_tests()
            broken = sorted(t for t in p2p if full.get(t) != "passed")
            entry["p2p_broken"] = broken[:20]
            res.log.append(entry)
            if not broken:
                res.patch, res.passed, res.failing = wb.diff(), True, []
                return res
            feedback = ("\n## Your previous edits are applied (files above show them). They broke existing tests:\n"
                        + "\n".join(broken[:15]) + "\n```\n" + full_tail[-3500:] + "\n```\nFix the regression.\n")
            continue
        res.log.append(entry)
        res.failing = failing
        feedback = "\n## Your previous edits are applied (the files above show the current content).\n"
        if problems:
            feedback += "Some edit blocks failed:\n" + "\n".join(f"- {p}" for p in problems) + "\n"
        if failing:
            feedback += ("These acceptance checks still fail:\n" + "\n".join(f"- {t}" for t in failing[:12])
                         + "\n```\n" + tail[-4000:] + "\n```\nChange the implementation so they pass.\n")
            if rnd + 1 >= show_tests_from:
                feedback += ("\nThe failing checks, for reference (do not edit them; change the implementation):\n"
                             "```python\n" + failing_test_source(test_code, failing)[:6000] + "\n```\n")
    res.patch = wb.diff()
    return res
