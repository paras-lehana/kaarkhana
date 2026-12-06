"""Command line: `python -m kaarkhana run|validate|profile`.

Responsibility: wire the stages into one reproducible run and write every artefact under runs/<id>, tasks/ and
evidence/. Boundary: orchestration only; each stage owns its logic.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from kaarkhana import models
from kaarkhana.adapters import get_adapter
from kaarkhana.factory import Line, build_task
from kaarkhana.llm import LLM, LLMConfig
from kaarkhana.models import Candidate, GateResult, TaskDraft
from kaarkhana.report import write_report
from kaarkhana.repo import RepoMirror
from kaarkhana.stages.harbor import validate, write_matrix
from kaarkhana.stages.ideate import ideate, novelty_gate
from kaarkhana.stages.package import write_task_package
from kaarkhana.stages.profile import profile_base
from kaarkhana.stages.select import select
from kaarkhana.workbench import Workbench, build_image


def _dump(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False, default=str) + "\n", encoding="utf-8",
                    newline="\n")


def _harbor_bin(given: str) -> str:
    """`harbor` on PATH, else the one installed next to this interpreter (a venv run without activation)."""
    if given and given != "harbor":
        return given
    found = shutil.which("harbor") or str(Path(sys.executable).with_name("harbor"))
    return found


def _say(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _draft_record(d: TaskDraft) -> dict[str, Any]:
    return {"task": d.task_name, "status": d.status, "candidate": d.candidate.to_dict(),
            "gates": {k: g.to_dict() for k, g in d.gates.items()}, "f2p": d.f2p, "instruction": d.instruction_md,
            "test_path": d.test_path, "test_code": d.test_code, "patch": d.patch, "history": d.history}


def cmd_run(args: argparse.Namespace) -> int:
    adapter = get_adapter(args.repo)
    run_dir, cache = Path(args.runs) / args.run_id, Path(args.cache)
    llm = LLM(LLMConfig.from_env(), run_dir / "cassette")
    _say(f"run {args.run_id}: repo {adapter.spec.slug}@{adapter.spec.base_ref} llm mode {llm.cfg.mode}")
    mirror = RepoMirror(adapter.spec, cache, upstream=args.upstream)
    image = build_image(adapter, cache)
    _say(f"P0 profile: image {image}")
    wb = Workbench(adapter, image, run_dir / "work" / "_profile")
    try:
        prof = profile_base(wb, runs=args.profile_runs)
    finally:
        wb.close()
    p2p = prof.pop("p2p")
    _dump(run_dir / "profile.json", prof)
    _dump(run_dir / "pass_to_pass.json", p2p)
    _say(f"P0 base: {prof['stable_passing']} stable passing, {len(prof['flaky'])} flaky, "
         f"{len(prof['failing_at_base'])} failing")

    cands = ideate(llm, adapter, mirror, args.candidates)
    _dump(run_dir / "candidates.json", [c.to_dict() for c in cands])
    paths = (adapter.spec.source_dir,)
    novelty = {c.id: novelty_gate(c, mirror, paths) for c in cands}
    _dump(run_dir / "novelty.json", {k: g.to_dict() for k, g in novelty.items()})
    invalid = {k for k, g in novelty.items() if not g.passed}
    _say(f"P1 ideate: {len(cands)} candidates; G1 novelty rejected {len(invalid)}: {sorted(invalid)}")

    sel = select(cands, args.build, invalid_ids=invalid)
    waves = [sel]
    _say(f"P2 select: building {[c.id for c in sel.selected]}")

    models.PROGRESS = _say
    line = Line(adapter, mirror, llm, image, run_dir / "work", set(p2p))
    drafts: list[TaskDraft] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        batch = sel.selected
        while batch:
            drafts += list(pool.map(lambda c: build_task(line, c), batch))
            passed = [d.candidate for d in drafts if d.status == "passed"]
            if len(passed) >= args.ship or len(waves) >= args.waves:
                break
            # Next wave: variation must hold among the tasks that ship, so candidates that only clashed with a
            # rejected task are eligible again; each must still differ from every task that passed.
            built = {d.candidate.id for d in drafts}
            nxt = select([c for c in cands if c.id not in built], max(args.ship - len(passed), args.workers),
                         invalid_ids=invalid, keep=passed)
            waves.append(nxt)
            batch = nxt.selected
            if batch:
                _say(f"P2 select wave {len(waves)}: {len(passed)} passed so far; building {[c.id for c in batch]}")
    _dump(run_dir / "selection.json", {**sel.to_dict(), "later_waves": [w.to_dict() for w in waves[1:]]})
    (run_dir / "variation.md").write_text(
        sel.to_markdown() + "".join(f"\n\n## Wave {i}: candidates kept apart from the tasks that passed earlier\n\n"
                                    + w.to_markdown() for i, w in enumerate(waves[1:], start=2)),
        encoding="utf-8", newline="\n")
    for d in drafts:
        d.gates = {"G1_novelty": novelty[d.candidate.id], **d.gates}
        d.p2p = p2p
        _dump(run_dir / "drafts" / f"{d.slug}.json", _draft_record(d))
        why = next((h.get("reason", "") for h in reversed(d.history) if h.get("event") in ("rejected", "crashed")), "")
        _say(f"  {d.task_name}: {d.status} passed={[k for k, g in d.gates.items() if g.passed]}"
             + (f" why={why[:160]}" if why else ""))
    shipped = [d for d in drafts if d.status == "passed"][: args.ship]

    out = Path(args.tasks)
    task_dirs = [write_task_package(d, adapter.spec, adapter, out, evidence={"run_id": args.run_id})
                 for d in shipped]
    _say(f"P6 packaged {len(task_dirs)} tasks into {out}")
    harbor: dict[str, Any] = {}
    if task_dirs and not args.skip_harbor:
        try:
            harbor = validate(task_dirs, run_dir / "jobs", harbor_bin=_harbor_bin(args.harbor),
                              concurrency=args.workers)
            write_matrix(harbor, run_dir / "harbor-matrix.md", run_dir / "harbor-matrix.json")
            _say("G9 harbor: " + ", ".join(f"{k}={'PASS' if v.get('passed') else 'FAIL'}" for k, v in harbor.items()))
        except (OSError, RuntimeError) as exc:  # the run's other evidence is still written
            _say(f"G9 harbor: could not run ({type(exc).__name__}: {exc}); validate later with "
                 f"`python -m kaarkhana validate --tasks {out}`")
    _dump(run_dir / "llm_calls.json", llm.calls)
    _dump(run_dir / "summary.json", {
        "run_id": args.run_id, "repo": adapter.spec.slug, "base_commit": adapter.spec.base_commit,
        "upstream_commit": mirror.upstream,
        "args": {k: getattr(args, k) for k in ("repo", "candidates", "build", "ship", "waves", "profile_runs")},
        "llm_models": list(llm.cfg.models), "llm_mode": llm.cfg.mode, "llm_calls": len(llm.calls),
        "llm_cached": sum(1 for c in llm.calls if c["cached"]), "candidates": len(cands),
        "novelty_rejected": sorted(invalid), "built": [d.task_name for d in drafts],
        "status": {d.task_name: d.status for d in drafts}, "shipped": [d.task_name for d in shipped],
        "harbor": {k: {"nop": v.get("nop", {}).get("reward"), "oracle": v.get("oracle", {}).get("reward"),
                       "passed": v.get("passed")} for k, v in harbor.items()},
    })
    report = write_report(run_dir, run_dir / "report.html")
    _say(f"done: shipped {len(shipped)}/{len(drafts)}; evidence page {report}")
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    """Rerun a recorded run offline (no key, no network for the model) into a scratch folder and compare every
    task package's manifest with the shipped one. Exit 0 only if every package is byte-identical."""
    src = Path(args.runs) / args.run_id
    summary = json.loads((src / "summary.json").read_text(encoding="utf-8"))
    rec = summary.get("args", {})
    upstream = summary.get("upstream_commit") or next(
        iter(json.loads((src / "novelty.json").read_text(encoding="utf-8")).values()))["details"]["upstream_commit"]
    out = Path(args.out)
    shutil.copytree(src / "cassette", out / args.run_id / "cassette", dirs_exist_ok=True)
    os.environ["KK_LLM_MODE"] = "replay"
    run_args = argparse.Namespace(
        repo=rec.get("repo", summary["repo"].split("/")[-1]), run_id=args.run_id,
        candidates=rec.get("candidates", summary["candidates"]), build=rec.get("build", len(summary["built"])),
        ship=rec.get("ship", max(1, len(summary["shipped"]))), waves=rec.get("waves", 1), workers=args.workers,
        profile_runs=rec.get("profile_runs", 3), skip_harbor=True, upstream=upstream, runs=str(out),
        cache=args.cache, tasks=str(out / "tasks"), harbor=args.harbor)
    cmd_run(run_args)
    shipped = Path(args.tasks)
    rows = []
    for name in summary["shipped"]:
        a, b = shipped / name / "manifest.sha256", out / "tasks" / name / "manifest.sha256"
        same = a.exists() and b.exists() and a.read_bytes() == b.read_bytes()
        rows.append((name, same))
        _say(f"replay {name}: {'identical' if same else 'DIFFERENT'}")
    ok = bool(rows) and all(s for _, s in rows)
    _say(f"replay: {sum(s for _, s in rows)}/{len(rows)} task packages byte-identical to {shipped}")
    return 0 if ok else 1


def _draft_from_record(rec: dict[str, Any], slug: str, repo_key: str, p2p: list[str]) -> TaskDraft:
    return TaskDraft(slug=slug, candidate=Candidate.from_dict(rec["candidate"]), instruction_md=rec["instruction"],
                     test_path=rec["test_path"], test_code=rec["test_code"], patch=rec["patch"], f2p=rec["f2p"],
                     p2p=p2p, gates={k: GateResult(**g) for k, g in rec["gates"].items()},
                     history=rec["history"], status=rec["status"], repo_key=repo_key)


def cmd_package(args: argparse.Namespace) -> int:
    """Rebuild a finished run's shipped task packages from its draft records: no model, no Docker. Used after a
    packaging fix, so the published packages stay what the current code writes."""
    run_dir = Path(args.runs) / args.run_id
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    adapter = get_adapter(summary.get("args", {}).get("repo", "click"))
    p2p = json.loads((run_dir / "pass_to_pass.json").read_text(encoding="utf-8"))
    key = adapter.spec.key
    prefix = f"{key}-"
    for name in summary["shipped"]:
        slug = name[len(prefix):] if name.startswith(prefix) else name
        rec = json.loads((run_dir / "drafts" / f"{slug}.json").read_text(encoding="utf-8"))
        draft = _draft_from_record(rec, slug, key, p2p)
        path = write_task_package(draft, adapter.spec, adapter, Path(args.tasks), evidence={"run_id": args.run_id})
        _say(f"package {name}: written to {path}")
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    run_dir = Path(args.runs) / args.run_id
    print(write_report(run_dir, Path(args.out) if args.out else run_dir / "report.html"))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    dirs = sorted(p for p in Path(args.tasks).iterdir() if (p / "task.toml").exists())
    results = validate(dirs, Path(args.jobs), harbor_bin=_harbor_bin(args.harbor), concurrency=args.workers)
    write_matrix(results, Path(args.jobs) / "harbor-matrix.md", Path(args.jobs) / "harbor-matrix.json")
    ok = all(v.get("passed") for v in results.values())
    _say(("PASS" if ok else "FAIL") + f": {sum(v.get('passed', False) for v in results.values())}/{len(results)}")
    return 0 if ok else 1


def cmd_profile(args: argparse.Namespace) -> int:
    adapter = get_adapter(args.repo)
    image = build_image(adapter, Path(args.cache))
    wb = Workbench(adapter, image, Path(args.runs) / "profile-only" / "work")
    try:
        prof = profile_base(wb, runs=args.profile_runs)
    finally:
        wb.close()
    prof.pop("p2p")
    print(json.dumps(prof, indent=1))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="kaarkhana", description="Guarded coding-task factory for Harbor")
    sub = ap.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="generate, validate and package tasks")
    run.add_argument("--repo", default="click")
    run.add_argument("--run-id", default=time.strftime("run-%Y%m%d-%H%M%S"))
    run.add_argument("--candidates", type=int, default=12)
    run.add_argument("--build", type=int, default=7, help="how many selected candidates go down the line")
    run.add_argument("--ship", type=int, default=5, help="target: stop once this many tasks passed every gate")
    run.add_argument("--waves", type=int, default=3, help="selection waves: a later wave backfills candidates "
                                                        "that only clashed with rejected tasks")
    run.add_argument("--workers", type=int, default=4)
    run.add_argument("--profile-runs", type=int, default=3)
    run.add_argument("--skip-harbor", action="store_true")
    run.add_argument("--upstream", default="", help="pin the upstream commit G1 searches (a replay passes the "
                                                    "recorded upstream_commit)")
    val = sub.add_parser("validate", help="Harbor nop/oracle matrix for packaged tasks")
    val.add_argument("--jobs", default="runs/validate/jobs")
    val.add_argument("--workers", type=int, default=4)
    prof = sub.add_parser("profile", help="base-commit suite profile only")
    prof.add_argument("--repo", default="click")
    prof.add_argument("--profile-runs", type=int, default=3)
    rep = sub.add_parser("report", help="HTML evidence page for a finished run")
    rep.add_argument("--run-id", required=True)
    rep.add_argument("--out", default="")
    rpl = sub.add_parser("replay", help="rerun a recorded run offline and compare its packages byte for byte")
    rpl.add_argument("--run-id", default="sample")
    rpl.add_argument("--out", default="/tmp/kaarkhana-replay")
    rpl.add_argument("--workers", type=int, default=4)
    pkg = sub.add_parser("package", help="rebuild a run's shipped task packages from its draft records")
    pkg.add_argument("--run-id", default="sample")
    for p in (run, val, prof, rep, rpl, pkg):
        p.add_argument("--runs", default="runs")
        p.add_argument("--cache", default="cache")
        p.add_argument("--tasks", default="tasks")
        p.add_argument("--harbor", default="harbor")
    args = ap.parse_args(argv)
    commands = {"run": cmd_run, "validate": cmd_validate, "profile": cmd_profile, "report": cmd_report,
                "replay": cmd_replay, "package": cmd_package}
    return commands[args.cmd](args)
