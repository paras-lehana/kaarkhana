"""Responsibility: pick N task candidates that differ for real (grid axes, wording, touched files) and record why others lost.
Boundary: pure computation on Candidate records; the caller writes the report to evidence/variation.md.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from kaarkhana.models import CHANGE_KINDS, SUBSYSTEMS, SURFACES, Candidate

AXES = ("subsystem", "change_kind", "surface")
_GRID = {"subsystem": SUBSYSTEMS, "change_kind": CHANGE_KINDS, "surface": SURFACES}
MAX_SHARED_AXES = 1  # a pair may share at most one axis value
COSINE_LIMIT = 0.5  # text cosine above this is a re-skin
JACCARD_LIMIT = 0.5  # touched-file Jaccard above this, within one subsystem, is the same change
WEIGHTS = (0.5, 0.3, 0.2)  # axes, text, files

_TOKEN_RE = re.compile(r"[a-z0-9]+")
# Small English stopword list plus words every task in this factory uses (they carry no signal between tasks).
_STOPWORDS = frozenset(
    """
    the and for with that this from into onto are was were will can could should would must may might shall when
    which while who whom whose what where why how its has have had not but all any each both either neither
    than then them they their there these those such only also more most other same been being does did doing done
    out our your you per via upon over under about after before above below between through within without again
    very just like yes use uses used using let lets get gets got set sets make makes made one two new add adds
    added adding support supports supported allow allows allowed feature features user users click
    """.split()
)


@dataclass
class SelectionReport:
    """The chosen tasks, every rejection with its reason, and the evidence that the chosen set is spread out."""

    selected: list[Candidate]
    rejected: list[dict[str, Any]]  # id, title, kind, reason
    pairwise: list[dict[str, Any]]  # a, b, distance, overlap, cosine, jaccard (selected pairs only)
    coverage: dict[str, int]
    shortfall: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "selected": [c.to_dict() for c in self.selected],
            "rejected": [dict(r) for r in self.rejected],
            "pairwise": [dict(p) for p in self.pairwise],
            "coverage": dict(self.coverage),
            "shortfall": self.shortfall,
        }

    def to_markdown(self) -> str:
        return _render_markdown(self)


# ---------------------------------------------------------------- similarity measures


def _bag(text: str) -> Counter[str]:
    return Counter(t for t in _TOKEN_RE.findall(text.lower()) if len(t) >= 3 and t not in _STOPWORDS)


def text_cosine(a: str, b: str) -> float:
    """Bag-of-words cosine similarity (lower-cased tokens of length >= 3, stopwords dropped); 0.0 if either is empty."""
    ca, cb = _bag(a), _bag(b)
    if not ca or not cb:
        return 0.0
    dot = sum(ca[t] * cb[t] for t in sorted(ca.keys() & cb.keys()))
    norm = math.sqrt(sum(v * v for v in ca.values())) * math.sqrt(sum(v * v for v in cb.values()))
    return round(dot / norm, 6)


def _norm_path(p: str) -> str:
    return p.strip().replace("\\", "/").removeprefix("./")


def file_jaccard(a: list[str], b: list[str]) -> float:
    """Jaccard similarity of two touched-file lists; 0.0 when both are empty."""
    sa = {_norm_path(p) for p in a if p.strip()}
    sb = {_norm_path(p) for p in b if p.strip()}
    union = sa | sb
    return round(len(sa & sb) / len(union), 6) if union else 0.0


def axis_overlap(a: Candidate, b: Candidate) -> int:
    """How many of (subsystem, change_kind, surface) the two candidates share."""
    return sum(x == y for x, y in zip(a.cell, b.cell))


def _text(c: Candidate) -> str:
    return " ".join([c.title, c.summary, *c.acceptance])


def pair_distance(a: Candidate, b: Candidate) -> float:
    """0.5 * axis difference + 0.3 * text difference + 0.2 * file difference; 0 = identical, 1 = nothing shared."""
    wa, wt, wf = WEIGHTS
    d = (
        wa * (1 - axis_overlap(a, b) / len(AXES))
        + wt * (1 - text_cosine(_text(a), _text(b)))
        + wf * (1 - file_jaccard(a.files_likely, b.files_likely))
    )
    return round(d, 6)


def _join_and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def conflict(a: Candidate, b: Candidate) -> str | None:
    """Why the pair is too similar to ship together, or None if it is fine."""
    reasons: list[str] = []
    shared = [f"{axis} ({getattr(a, axis)})" for axis in AXES if getattr(a, axis) == getattr(b, axis)]
    if len(shared) > MAX_SHARED_AXES:
        reasons.append("shares " + _join_and(shared))
    cos = text_cosine(_text(a), _text(b))
    if cos > COSINE_LIMIT:
        reasons.append(f"text cosine {cos:.3f} > {COSINE_LIMIT}")
    jac = file_jaccard(a.files_likely, b.files_likely)
    if jac > JACCARD_LIMIT and a.subsystem == b.subsystem:
        reasons.append(f"touched-file Jaccard {jac:.3f} > {JACCARD_LIMIT} in the same subsystem ({a.subsystem})")
    return "; ".join(reasons) or None


# ---------------------------------------------------------------- selection


def _off_grid(c: Candidate) -> str | None:
    bad = [f"{axis}={getattr(c, axis)!r}" for axis in AXES if getattr(c, axis) not in _GRID[axis]]
    return ", ".join(bad) if bad else None


def _reject(c: Candidate, kind: str, reason: str) -> dict[str, Any]:
    return {"id": c.id, "title": c.title, "kind": kind, "reason": reason}


def _screen(candidates: list[Candidate], invalid_ids: set[str] | frozenset[str]) -> tuple[list[Candidate], list[dict[str, Any]]]:
    """Drop duplicate ids, off-grid cells and ids that failed an earlier gate; the pool is sorted by id."""
    pool: list[Candidate] = []
    rejected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for c in sorted(candidates, key=lambda c: c.id):
        bad_axes = _off_grid(c)
        if c.id in seen:
            rejected.append(_reject(c, "duplicate-id", "duplicate id: another candidate already uses this id"))
        elif bad_axes:
            rejected.append(_reject(c, "off-grid", f"off-grid: {bad_axes} is not on the variation grid"))
        elif c.id in invalid_ids:
            rejected.append(_reject(c, "invalid", "invalid: failed an earlier gate (e.g. G1 novelty)"))
        else:
            pool.append(c)
        seen.add(c.id)
    return pool, rejected


def _greedy(pool: list[Candidate], n: int, keep: list[Candidate] | tuple[Candidate, ...] = ()) -> list[Candidate]:
    """Max-min greedy over conflict-free candidates; ties go to the lowest id because the pool is id-sorted.

    `keep` are tasks already chosen in an earlier wave (they passed): new picks must be distinct from them and are
    placed as far from them as possible. Returns the new picks only."""
    if n <= 0 or not pool:
        return []
    everyone = [*keep, *pool]
    dist = {(a.id, b.id): pair_distance(a, b) for a in everyone for b in everyone if a.id != b.id}
    if keep:
        selected, remaining = list(keep), list(pool)
    else:
        first = max(pool, key=lambda c: round(sum(dist[(c.id, o.id)] for o in pool if o.id != c.id), 6))
        selected, remaining = [first], [c for c in pool if c.id != first.id]
    while len(selected) < len(keep) + n:
        eligible = [c for c in remaining if all(conflict(c, s) is None for s in selected)]
        if not eligible:
            break
        best = max(eligible, key=lambda c: min(dist[(c.id, s.id)] for s in selected))
        selected.append(best)
        remaining.remove(best)
    return selected[len(keep):]


def _pairwise(selected: list[Candidate]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for i, a in enumerate(selected):
        for b in selected[i + 1 :]:
            rows.append(
                {
                    "a": a.id,
                    "b": b.id,
                    "distance": round(pair_distance(a, b), 4),
                    "overlap": axis_overlap(a, b),
                    "cosine": round(text_cosine(_text(a), _text(b)), 4),
                    "jaccard": round(file_jaccard(a.files_likely, b.files_likely), 4),
                }
            )
    return rows


def _coverage(selected: list[Candidate]) -> dict[str, int]:
    return {
        "subsystems": len({c.subsystem for c in selected}),
        "subsystems_total": len(SUBSYSTEMS),
        "change_kinds": len({c.change_kind for c in selected}),
        "change_kinds_total": len(CHANGE_KINDS),
        "surfaces": len({c.surface for c in selected}),
        "surfaces_total": len(SURFACES),
        "cells": len({c.cell for c in selected}),
    }


def select(candidates: list[Candidate], n: int, invalid_ids: set[str] | frozenset[str] = frozenset(),
           keep: list[Candidate] | tuple[Candidate, ...] = ()) -> SelectionReport:
    """Choose up to n mutually distinct candidates; never relaxes the conflict rule, reports any shortfall instead.

    `keep` (a later wave): tasks that already passed. Variation must hold among the tasks that ship, so a candidate
    that only clashed with a task that was later rejected becomes eligible again; it must still differ from `keep`."""
    kept = {c.id for c in keep}
    pool, rejected = _screen([c for c in candidates if c.id not in kept], invalid_ids)
    selected = _greedy(pool, n, keep)
    chosen = {c.id for c in selected}
    against = [*keep, *selected]
    for c in pool:
        if c.id in chosen:
            continue
        clash = next(((s, why) for s in against if (why := conflict(c, s)) is not None), None)
        if clash is not None:
            s, why = clash
            rejected.append(_reject(c, "near-duplicate", f"near-duplicate of {s.id} ({s.title}): {why}"))
        else:
            rejected.append(_reject(c, "not-needed", f"not needed: the requested {n} tasks were already selected"))
    rejected.sort(key=lambda r: r["id"])
    return SelectionReport(
        selected=selected,
        rejected=rejected,
        pairwise=_pairwise(against),
        coverage=_coverage(against),
        shortfall=max(0, n - len(selected)),
    )


# ---------------------------------------------------------------- evidence rendering


def _cell(text: str) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def _render_markdown(r: SelectionReport) -> str:
    requested = len(r.selected) + r.shortfall
    pool = len(r.selected) + len(r.rejected)
    cov = r.coverage
    out = [
        "# Variation evidence",
        "",
        f"Selected {len(r.selected)} of {pool} candidates (requested {requested}). Coverage: "
        f"{cov.get('subsystems', 0)}/{cov.get('subsystems_total', len(SUBSYSTEMS))} subsystems, "
        f"{cov.get('change_kinds', 0)}/{cov.get('change_kinds_total', len(CHANGE_KINDS))} change kinds, "
        f"{cov.get('surfaces', 0)}/{cov.get('surfaces_total', len(SURFACES))} surfaces.",
        "",
    ]
    if r.shortfall:
        out += [
            f"**Shortfall: {r.shortfall}.** Only {len(r.selected)} of the {requested} requested tasks could be chosen "
            "without a near-duplicate; the selector stops here instead of relaxing the rule.",
            "",
        ]
    out += ["## Selected tasks (variation grid)", "", "| # | Title | Subsystem | Change kind | Surface | Files |",
            "|---|---|---|---|---|---|"]
    for i, c in enumerate(r.selected, start=1):
        files = ", ".join(f"`{_cell(f)}`" for f in c.files_likely) or "-"
        out.append(f"| {i} | {_cell(c.title)} | {c.subsystem} | {c.change_kind} | {c.surface} | {files} |")
    out += ["", "## Pairwise distance", ""]
    if r.pairwise:
        ds = [p["distance"] for p in r.pairwise]
        out += [
            f"Min {min(ds):.3f}, mean {sum(ds) / len(ds):.3f} over {len(ds)} pairs "
            "(distance = 0.5 x axis difference + 0.3 x text difference + 0.2 x file difference; 1.0 = nothing shared).",
            "",
            "| A | B | Distance | Shared axes | Text cosine | File Jaccard |",
            "|---|---|---|---|---|---|",
        ]
        out += [
            f"| {p['a']} | {p['b']} | {p['distance']:.3f} | {p['overlap']} | {p['cosine']:.3f} | {p['jaccard']:.3f} |"
            for p in r.pairwise
        ]
    else:
        out.append("Fewer than two tasks selected, so there are no pairs.")
    out += ["", "## Rejected candidates", ""]
    if r.rejected:
        out += ["| ID | Title | Reason |", "|---|---|---|"]
        out += [f"| {_cell(x['id'])} | {_cell(x['title'])} | {_cell(x['reason'])} |" for x in r.rejected]
    else:
        out.append("None.")
    out += [
        "",
        "## Rule",
        "",
        "Two shipped tasks may share at most one of the three grid axes (subsystem, change kind, surface), must have "
        "a bag-of-words text cosine of at most 0.5, and may not touch mostly the same files (Jaccard above 0.5) inside "
        "one subsystem; among the candidates that pass, the selector greedily adds the one farthest from everything "
        "already chosen, so a re-skinned variant of an idea is rejected instead of being counted as variation.",
        "",
    ]
    return "\n".join(out)
