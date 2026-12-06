"""Evidence report: one self-contained HTML page per run (no scripts, no external assets).

Responsibility: turn runs/<id>/ (summary, profile, candidates, novelty, selection, drafts, Harbor matrix, model calls)
into a page a judge can read in two minutes. Boundary: read-only over the run directory.
"""

from __future__ import annotations

import html
import json
from collections import Counter
from pathlib import Path
from typing import Any

GATES = [("G1_novelty", "G1", "novel"), ("G2_statement", "G2", "statement"), ("G8_fairness", "G8", "fair tests"),
         ("G3_fail_at_base", "G3", "fail at base"), ("G4_pass_with_patch", "G4", "pass with patch"),
         ("G5_no_regression", "G5", "no regression"), ("G6_stability", "G6", "stable"),
         ("G7_mutation", "G7", "mutation"), ("G9_harbor", "G9", "Harbor nop/oracle")]

CSS = """
:root{--ink:#14181f;--mute:#5b6472;--line:#e3e6ea;--blue:#176eb8;--orange:#dc8335;--ok:#1d8a4e;--bad:#c0392b;
--bg:#f6f7f9;--card:#fff}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
color:var(--ink);background:var(--bg)}
header{background:#0b0d12;color:#fff;padding:28px 40px 24px}header h1{margin:0;font-size:30px;letter-spacing:.2px}
header h1 span{color:var(--orange)}header p{margin:6px 0 0;color:#c9ced6}code{font:13px ui-monospace,Consolas,monospace}
main{max-width:1240px;margin:0 auto;padding:24px 40px 60px}h2{font-size:19px;margin:34px 0 12px}
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:12px}.kpi{background:var(--card);border:1px solid var(--line);
border-radius:10px;padding:14px 16px}.kpi b{display:block;font-size:30px;line-height:1.1;color:var(--blue)}
.kpi span{color:var(--mute);font-size:13px}.kpi.o b{color:var(--orange)}
.funnel{display:flex;gap:6px;align-items:stretch}.step{flex:1;background:var(--card);border:1px solid var(--line);
border-radius:10px;padding:12px 14px;position:relative}.step b{font-size:24px;color:var(--ink)}.step span{display:block;
color:var(--mute);font-size:13px}.bar{height:6px;border-radius:3px;background:var(--blue);margin-top:8px}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:10px;
overflow:hidden}th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{background:#eef1f5;font-size:12px;text-transform:uppercase;letter-spacing:.4px;color:var(--mute)}
td.c{text-align:center}.ok{color:var(--ok);font-weight:700}.bad{color:var(--bad);font-weight:700}.na{color:#a0a6b0}
.tag{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;background:#e8f1fa;color:var(--blue);
margin:0 4px 2px 0}.tag.o{background:#fbefe4;color:#a85a17}.tag.g{background:#eef1f5;color:var(--mute)}
.cards{display:grid;grid-template-columns:1fr 1fr;gap:14px}.card{background:var(--card);border:1px solid var(--line);
border-radius:10px;padding:16px 18px}.card h3{margin:0 0 6px;font-size:16px}.card p{margin:6px 0;color:var(--mute)}
.mini{display:flex;gap:16px;margin:10px 0 4px;font-size:13px}.mini b{font-size:18px;display:block;color:var(--ink)}
details{margin-top:8px}summary{cursor:pointer;color:var(--blue);font-size:13px}
pre{white-space:pre-wrap;background:#0f1218;color:#d8dee9;padding:12px;border-radius:8px;font-size:12px;max-height:420px;
overflow:auto}.note{color:var(--mute);font-size:13px}footer{color:var(--mute);font-size:12px;margin-top:40px}
"""


def _load(path: Path, default: Any) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _e(value: Any) -> str:
    return html.escape(str(value))


def _mark(gate: dict[str, Any] | None) -> str:
    if gate is None:
        return '<td class="c na">-</td>'
    return f'<td class="c {"ok" if gate.get("passed") else "bad"}">{"&#10003;" if gate.get("passed") else "&#10007;"}</td>'


def _why(record: dict[str, Any]) -> str:
    for h in reversed(record.get("history", [])):
        if h.get("event") in ("rejected", "crashed"):
            return str(h.get("reason", ""))
    return ""


def _loops(record: dict[str, Any]) -> Counter[str]:
    """Critique loops actually taken: every retry a gate forced, by stage."""
    count: Counter[str] = Counter()
    for h in record.get("history", []):
        if h.get("event") == "draft" and not h.get("passed"):
            count["statement"] += 1
        elif h.get("event") in ("shape_rejected",) or (h.get("event") == "fairness" and not h.get("passed")):
            count["tests"] += 1
        elif h.get("event") == "fail_at_base" and h.get("critique"):
            count["tests"] += 1
        elif h.get("event") == "result" and not h.get("passed"):
            count["implement"] += 1
        elif h.get("event") == "report" and h.get("attempt", 1) > 1:
            count["mutation"] += 1
    return count


def build_report(run_dir: Path, tasks_dir: Path | None = None) -> str:
    summary = _load(run_dir / "summary.json", {})
    profile = _load(run_dir / "profile.json", {})
    cands = _load(run_dir / "candidates.json", [])
    novelty = _load(run_dir / "novelty.json", {})
    selection = _load(run_dir / "selection.json", {})
    harbor = _load(run_dir / "harbor-matrix.json", {})
    calls = _load(run_dir / "llm_calls.json", [])
    drafts = [_load(p, {}) for p in sorted((run_dir / "drafts").glob("*.json"))]
    for d in drafts:
        row = harbor.get(d.get("task"))
        if row is not None:
            d.setdefault("gates", {})["G9_harbor"] = {"passed": row.get("passed"), "details": row}

    shipped = summary.get("shipped", [])
    novel = len(cands) - len(summary.get("novelty_rejected", []))
    harbor_ok = sum(1 for r in harbor.values() if r.get("passed"))
    kill = [d["gates"]["G7_mutation"]["details"].get("kill_rate") for d in drafts
            if d.get("task") in shipped and "G7_mutation" in d.get("gates", {})]
    f2p = sum(len(d.get("f2p", [])) for d in drafts if d.get("task") in shipped)
    tokens = sum((c.get("usage") or {}).get("total_tokens", 0) for c in calls)
    final_wave = (selection.get("later_waves") or [selection])[-1]  # its rejections cover every unbuilt idea
    shipped_subsystems = {d.get("candidate", {}).get("subsystem") for d in drafts if d.get("task") in shipped}
    cov = selection.get("coverage", {})

    out = [f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,"
           f"initial-scale=1'><title>Kaarkhana evidence: {_e(summary.get('run_id', run_dir.name))}</title>"
           f"<style>{CSS}</style></head><body>"]
    out.append(f"<header><h1>Kaarkhana <span>evidence</span></h1><p>Run <code>{_e(summary.get('run_id', ''))}</code> on "
               f"<b>{_e(summary.get('repo', ''))}</b> at <code>{_e(str(summary.get('base_commit', ''))[:12])}</code> "
               f"&middot; models {_e(', '.join(summary.get('llm_models', [])))} &middot; {len(calls)} model calls"
               f"{f', {tokens:,} tokens' if tokens else ''}</p></header><main>")

    tiles = [(len(shipped), "tasks shipped", ""), (f"{harbor_ok}/{len(harbor)}" if harbor else "-",
             "Harbor nop 0.0 + oracle 1.0", "o"), (f2p, "fail-to-pass tests (shipped)", ""),
             (f"{min(kill):.2f}" if kill else "-", "lowest mutation kill rate", "o"),
             (f"{profile.get('stable_passing', 0):,}", "pass-to-pass tests guarded", ""),
             (f"{len(shipped_subsystems)}/{cov.get('subsystems_total', 10)}", "subsystems (shipped)", "o")]
    out.append("<div class=kpis>" + "".join(f"<div class='kpi {c}'><b>{_e(v)}</b><span>{_e(t)}</span></div>"
                                            for v, t, c in tiles) + "</div>")

    steps = [(len(cands), "ideas proposed (P1)"), (novel, "new upstream & base (G1)"),
             (len(drafts), "diverse, built (P2)"),
             (sum(1 for d in drafts if d.get("status") == "passed"), "passed G2-G8"), (len(shipped), "shipped"),
             (harbor_ok, "Harbor-validated (G9)")]
    top = max(1, steps[0][0])
    out.append("<h2>Funnel: every drop has a written reason</h2><div class=funnel>" + "".join(
        f"<div class=step><b>{n}</b><span>{_e(t)}</span><div class=bar style='width:{max(4, 100 * n / top):.0f}%'>"
        f"</div></div>" for n, t in steps) + "</div>")

    out.append("<h2>Gate matrix</h2><table><tr><th>task</th><th>cell (subsystem / change / surface)</th>" +
               "".join(f"<th title='{_e(full)}'>{short}<br><span style='text-transform:none'>{_e(full)}</span></th>"
                       for _, short, full in GATES) + "<th>status</th></tr>")
    for d in drafts:
        c, g = d.get("candidate", {}), d.get("gates", {})
        status = "shipped" if d.get("task") in shipped else d.get("status", "")
        out.append(f"<tr><td><b>{_e(d.get('task'))}</b><br><span class=note>{_e(c.get('title', ''))}</span></td>"
                   f"<td><span class=tag>{_e(c.get('subsystem'))}</span><span class='tag o'>{_e(c.get('change_kind'))}"
                   f"</span><span class='tag g'>{_e(c.get('surface'))}</span></td>" +
                   "".join(_mark(g.get(k)) for k, _, _ in GATES) +
                   f"<td class='{'ok' if status == 'shipped' else 'bad'}'>{_e(status)}</td></tr>")
    out.append("</table><p class=note>&#10003; passed, &#10007; failed, - not reached. G8 runs before G3 so unfair tests "
               "never reach Docker.</p>")

    out.append("<h2>Shipped tasks</h2>" + ("" if shipped else "<p class=note>None in this run.</p>") +
               "<div class=cards>")
    for d in drafts:
        if d.get("task") not in shipped:
            continue
        c, g = d.get("candidate", {}), d.get("gates", {})
        mut = g.get("G7_mutation", {}).get("details", {})
        impl = g.get("G4_pass_with_patch", {}).get("details", {})
        loops = _loops(d)
        out.append(
            f"<div class=card><h3>{_e(d.get('task'))}</h3><p>{_e(c.get('summary', ''))}</p><div class=mini>"
            f"<div><b>{len(d.get('f2p', []))}</b>fail-to-pass</div><div><b>{mut.get('killed', 0)}/"
            f"{mut.get('killed', 0) + mut.get('survived', 0)}</b>mutants killed</div><div><b>{impl.get('rounds', '-')}"
            f"</b>impl. rounds</div><div><b>{sum(loops.values())}</b>critique loops</div></div>"
            f"<details><summary>instruction.md (what the solver sees)</summary><pre>{_e(d.get('instruction', ''))}</pre>"
            f"</details><details><summary>hidden tests</summary><pre>{_e(d.get('test_code', ''))}</pre></details>"
            f"<details><summary>reference patch</summary><pre>{_e(d.get('patch', ''))}</pre></details></div>")
    out.append("</div>")

    out.append("<h2>Rejected, with reasons</h2><table><tr><th>idea</th><th>stage</th><th>reason</th></tr>")
    for cid, gate in novelty.items():
        if not gate.get("passed"):
            det = gate.get("details", {})
            hits, risky = det.get("hits", {}), det.get("nondeterministic", [])
            if hits:
                first = next(iter(hits.items()))
                why = (f"already exists: <code>{_e(first[0])}</code> "
                       f"<code>{_e(first[1][0] if first[1] else '')}</code>")
            else:
                why = f"not deterministically testable: {_e(', '.join(risky))}"
            out.append(f"<tr><td>{_e(cid)}</td><td>G1 screen</td><td>{why}</td></tr>")
    for r in final_wave.get("rejected", []):
        if r.get("kind") not in ("invalid", "not-needed"):
            out.append(f"<tr><td>{_e(r.get('id'))}</td><td>P2 {_e(r.get('kind'))}</td><td>{_e(r.get('reason'))}</td></tr>")
    for d in drafts:
        if d.get("status") != "passed":
            out.append(f"<tr><td>{_e(d.get('task'))}</td><td>factory</td><td>{_e(_why(d)[:400])}</td></tr>")
    spare = [r.get("id") for r in final_wave.get("rejected", []) if r.get("kind") == "not-needed"]
    out.append("</table>" + (f"<p class=note>Not built because enough diverse tasks were already selected (kept for "
                             f"a later run): {_e(', '.join(spare))}.</p>" if spare else ""))

    roles = Counter(c.get("role") for c in calls)
    models = Counter(c.get("model") for c in calls)
    out.append("<h2>Model calls (all recorded for offline replay)</h2><table><tr><th>role</th><th>calls</th></tr>" +
               "".join(f"<tr><td>{_e(r)}</td><td>{n}</td></tr>" for r, n in roles.most_common()) + "</table>"
               f"<p class=note>Models: {_e(', '.join(f'{m} ({n})' for m, n in models.most_common()))}. "
               f"Replay offline with <code>python -m kaarkhana replay --run-id {_e(run_dir.name)}</code>: no key, "
               "no network to the model, packages compared byte for byte.</p>")
    out.append("<footer>Generated by <code>python -m kaarkhana report</code> from the files in "
               f"<code>runs/{_e(run_dir.name)}/</code>.</footer></main></body></html>")
    return "\n".join(out) + "\n"


def write_report(run_dir: Path, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_report(run_dir), encoding="utf-8", newline="\n")
    return out
