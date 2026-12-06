"""P1 ideation on the variation grid, and G1, the novelty (contamination) gate.

Responsibility: propose candidate features; reject any whose API already exists at base or upstream.
Boundary: model call through LLM; repository reads through RepoMirror.
"""

from __future__ import annotations

import re
import time

from kaarkhana.adapters.base import RepoAdapter
from kaarkhana.llm import LLM, extract_json
from kaarkhana.models import CHANGE_KINDS, SUBSYSTEMS, SURFACES, Candidate, GateResult
from kaarkhana.prompting import render
from kaarkhana.repo import RepoMirror

_SLUG = re.compile(r"[^a-z0-9]+")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def slugify(text: str, max_words: int = 5) -> str:
    words = [w for w in _SLUG.split(text.lower()) if w][:max_words]
    return "-".join(words) or "task"


def ideate(llm: LLM, adapter: RepoAdapter, mirror: RepoMirror, count: int = 12) -> list[Candidate]:
    spec = adapter.spec
    changes = mirror.show("CHANGES.md")[:9000]
    prompt = render(
        "ideate",
        repo=spec.slug,
        base_ref=spec.base_ref,
        outline=adapter.outline(mirror.show, mirror.files()),
        changes=changes,
        subsystems=", ".join(SUBSYSTEMS),
        change_kinds=", ".join(CHANGE_KINDS),
        surfaces=", ".join(SURFACES),
        count=str(count),
    )
    reply = llm.chat("ideate", [{"role": "user", "content": prompt}], temperature=0.7)
    raw = extract_json(reply.text)
    items = raw.get("candidates", raw) if isinstance(raw, dict) else raw
    seen: set[str] = set()
    out: list[Candidate] = []
    for item in items:
        cand = Candidate.from_dict(item)
        cand.id = slugify(cand.id or cand.title)
        if cand.id in seen:
            continue
        seen.add(cand.id)
        out.append(cand)
    return out


_KWARG = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*=")
_STOP = {"click", "self", "None", "True", "False", "str", "int", "bool", "list", "dict", "float", "tuple", "callable",
         "Callable", "value", "name", "type", "default", "args", "kwargs", "ctx", "param", "Optional", "Any"}


def _probe_terms(cand: Candidate) -> list[str]:
    """Only the identifiers a candidate claims are NEW: its novelty terms, the keyword names it adds
    (`Option(exclusive_with=...)` -> exclusive_with) and new leaf names (`click.IPNetwork` -> IPNetwork).
    Existing classes named as context (`Option`, `CompletionItem`) are not probed."""
    terms: set[str] = set()
    for api in cand.public_api:
        terms.update(_KWARG.findall(api))  # new keyword arguments, e.g. exclusive_with
    for phrase in cand.novelty_terms:  # identifiers the ideation step declared as new
        terms.update(_IDENT.findall(phrase.split(".")[-1] if "(" not in phrase else phrase))
    return sorted(t for t in terms if t not in _STOP and len(t) >= 4 and not t.startswith("__"))


_NONDETERMINISTIC = re.compile(r"\b(time-?outs?|sleep\w*|threads?|threading|async\w*|random\w*|network|sockets?|https?|"
                               r"signals?|wall[- ]clock|datetime\.now|time\.time|subprocess|concurren\w+)\b",
                               re.IGNORECASE)


def nondeterministic_terms(cand: Candidate) -> list[str]:
    """Words that mark a feature whose tests would depend on time, threads, randomness or the network. Only the
    behaviour (title, API, acceptance rules) is read: a summary may name a use case ("useful for timeouts")
    without the feature itself depending on time."""
    text = " ".join([cand.title, *cand.public_api, *cand.acceptance])
    return sorted({m.group(0).lower() for m in _NONDETERMINISTIC.finditer(text)})


def novelty_gate(cand: Candidate, mirror: RepoMirror, paths: tuple[str, ...]) -> GateResult:
    """G1: none of the candidate's new identifiers may exist (as a whole word in source) at base or upstream, and the
    feature must be testable deterministically (no timing, threads, randomness or network)."""
    t0 = time.time()
    hits: dict[str, list[str]] = {}
    for term in _probe_terms(cand):
        for label, ref in (("base", mirror.spec.base_commit), ("upstream", mirror.upstream)):
            found = mirror.grep(term, ref, paths)
            if found:
                hits[f"{term}@{label}"] = found
    risky = nondeterministic_terms(cand)
    return GateResult(
        name="G1_novelty",
        passed=not hits and not risky,
        details={"terms": _probe_terms(cand), "upstream_commit": mirror.upstream, "hits": hits,
                 "nondeterministic": risky},
        seconds=round(time.time() - t0, 2),
    )
