"""Responsibility: run `harbor run -a nop` and `-a oracle` on packaged tasks and read each trial's reward and exception.
Boundary: shells out to the Harbor CLI and reads its result.json files; never edits a task package.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

#: Reward each reference agent must get for a task to pass validation.
EXPECTED = {"nop": 0.0, "oracle": 1.0}
RUN_TIMEOUT_SEC = 3600


def harbor_command(harbor_bin: str, task_dir: Path, agent: str, job_root: Path, job_name: str) -> list[str]:
    return [harbor_bin, "run", "-p", str(task_dir), "-a", agent, "-k", "1", "-o", str(job_root),
            "--job-name", job_name, "--no-delete", "-y", "-n", "1"]


def find_trial_results(job_dir: Path, task_dir: Path) -> list[Path]:
    """result.json of every trial of this task in a job dir (trial dir = task dir name[:32] + "__" + 7 chars)."""
    prefix = task_dir.name[:32].rstrip("_-") + "__"
    if not job_dir.is_dir():
        return []
    return sorted(p / "result.json" for p in job_dir.iterdir()
                  if p.is_dir() and p.name.startswith(prefix) and (p / "result.json").is_file())


def read_trial(result_path: Path) -> tuple[float | None, str | None]:
    """(reward, exception) from a trial's result.json; reward None means Harbor recorded no reward."""
    data = json.loads(result_path.read_text(encoding="utf-8"))
    rewards = (data.get("verifier_result") or {}).get("rewards") or {}
    reward = rewards.get("reward")
    exc = data.get("exception_info")
    exception = f"{exc.get('exception_type')}: {str(exc.get('exception_message'))[:400]}" if exc else None
    return (float(reward) if reward is not None else None), exception


def _tail(text: str | None, n: int = 600) -> str:
    return (text or "")[-n:].strip()


def run_one(task_dir: Path, agent: str, jobs_dir: Path, harbor_bin: str) -> dict[str, Any]:
    """One `harbor run` for one task and agent, in its own fresh job dir."""
    job_root = (jobs_dir / agent).resolve()
    job_name = task_dir.name
    job_dir = job_root / job_name
    if job_dir.exists():
        shutil.rmtree(job_dir)  # an existing job dir would be resumed, not re-run
    job_root.mkdir(parents=True, exist_ok=True)
    cmd = harbor_command(harbor_bin, task_dir.resolve(), agent, job_root, job_name)
    started = time.monotonic()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=RUN_TIMEOUT_SEC)
        log, code = proc.stdout + proc.stderr, proc.returncode
    except subprocess.TimeoutExpired as exc:
        log, code = f"timeout after {RUN_TIMEOUT_SEC}s\n{exc.stdout or ''}{exc.stderr or ''}", -1
    seconds = round(time.monotonic() - started, 1)
    (job_root / f"{job_name}.harbor.log").write_text(log if isinstance(log, str) else str(log),
                                                    encoding="utf-8", newline="\n")
    out: dict[str, Any] = {"reward": None, "exception": None, "trial_dir": "", "seconds": seconds}
    trials = find_trial_results(job_dir, task_dir)
    if len(trials) != 1:
        why = "0 trials: Harbor did not accept the task dir" if not trials else f"{len(trials)} trials, expected 1"
        out["exception"] = f"{why} (harbor exit {code}): {_tail(log)}"
        return out
    out["trial_dir"] = trials[0].parent.relative_to(jobs_dir.resolve().parent).as_posix()  # jobs/nop/<task>/..
    try:
        out["reward"], out["exception"] = read_trial(trials[0])
    except (OSError, ValueError, AttributeError) as exc:
        out["exception"] = f"unreadable result.json: {exc}"
    return out


def verdict(row: dict[str, Any], agents: tuple[str, ...]) -> bool:
    """Every reference agent ran cleanly and got exactly its expected reward."""
    checked = [a for a in agents if a in EXPECTED]
    return bool(checked) and all(
        row[a]["exception"] is None and row[a]["reward"] == EXPECTED[a] for a in checked)


def validate(task_dirs: list[Path], jobs_dir: Path, harbor_bin: str = "harbor", concurrency: int = 4,
             agents: tuple[str, ...] = ("nop", "oracle")) -> dict[str, dict[str, Any]]:
    """`{task_name: {agent: {reward, exception, trial_dir, seconds}, "passed": bool}}`.

    Agents run one after another (each builds the same image); tasks run in parallel within an agent.
    """
    dirs = [Path(d) for d in task_dirs]
    results: dict[str, dict[str, Any]] = {d.name: {} for d in dirs}
    for agent in agents:
        with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
            rows = pool.map(lambda d, a=agent: run_one(d, a, Path(jobs_dir), harbor_bin), dirs)
            for d, row in zip(dirs, rows):
                results[d.name][agent] = row
    for row in results.values():
        row["passed"] = verdict(row, tuple(agents))
    return results


def _fmt(cell: dict[str, Any] | None) -> str:
    if not cell:
        return "-"
    reward = "null" if cell["reward"] is None else repr(cell["reward"])
    return f"{reward} (exception)" if cell["exception"] else reward


def write_matrix(results: dict[str, dict[str, Any]], path_md: Path, path_json: Path) -> None:
    """Markdown table (task | nop | oracle | verdict | seconds) plus the full JSON."""
    lines = ["| task | nop | oracle | verdict | seconds |", "|---|---|---|---|---|"]
    for name, row in sorted(results.items()):
        seconds = sum(c.get("seconds", 0.0) for c in row.values() if isinstance(c, dict))
        lines.append(f"| {name} | {_fmt(row.get('nop'))} | {_fmt(row.get('oracle'))} | "
                     f"{'PASS' if row.get('passed') else 'FAIL'} | {seconds:.0f} |")
    passed = sum(1 for r in results.values() if r.get("passed"))
    lines.append(f"\n{passed}/{len(results)} tasks pass (nop = 0.0 and oracle = 1.0, no exceptions).")
    for path, text in ((path_md, "\n".join(lines) + "\n"),
                       (path_json, json.dumps(results, indent=2, sort_keys=True) + "\n")):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding="utf-8", newline="\n")
