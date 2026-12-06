"""A long-lived container built from the task's own environment image, used by every factory check.

Responsibility: run the repository's tests at base, with a patch, with feature tests, inside the exact image
Harbor will use; return `{node_id: outcome}` maps.
Boundary: no model calls and no gate decisions; stages and gates.py interpret the outcomes.
"""

from __future__ import annotations

import json
import re
import subprocess
import uuid
from pathlib import Path

from kaarkhana.adapters.base import RepoAdapter

TEMPLATES = Path(__file__).parent / "templates"
# Test-runner output that differs between identical runs. It is masked BEFORE any caller slices or quotes it, so a
# prompt that quotes a failure is a pure function of the code and the tests (and a replay finds it by exact key).
# Narrow on purpose: pytest prints durations with two decimals, so a feature's own "5s" in an assertion survives.
_RUNNER_VOLATILE = (
    (re.compile(r"\b\d+\.\d\ds\b"), "<T>s"),  # "in 63.08s", "0.01s call"
    (re.compile(r"\(\d+:\d\d:\d\d\)"), "(<T>)"),  # "(0:01:03)"
    (re.compile(r"0x[0-9a-fA-F]{6,}"), "0x<ADDR>"),  # object reprs
    (re.compile(r"pytest-\d+"), "pytest-<N>"),  # tmp_path counters
    (re.compile(r"results-[0-9a-f]{6}"), "results-<ID>"),
)


def stable_output(text: str) -> str:
    for pattern, repl in _RUNNER_VOLATILE:
        text = pattern.sub(repl, text)
    return text


FEATURE_TIMEOUT_S = 90  # one feature-test file: seconds normally; a hang (e.g. a mutant that loops) is cut here
SUITE_TIMEOUT_S = 900  # the whole suite: about a minute normally


def build_image(adapter: RepoAdapter, cache_dir: Path) -> str:
    """Build (or reuse) the environment image from the adapter's Dockerfile."""
    ctx = cache_dir / "env" / adapter.spec.key
    ctx.mkdir(parents=True, exist_ok=True)
    (ctx / "Dockerfile").write_text(adapter.spec.dockerfile, encoding="utf-8", newline="\n")
    subprocess.run(["docker", "build", "-q", "-t", adapter.spec.image_tag, str(ctx)], check=True,
                   capture_output=True)
    return adapter.spec.image_tag


class Workbench:
    """One container per worker. The repo lives at /repo; /work is a host-mounted scratch dir."""

    def __init__(self, adapter: RepoAdapter, image: str, work_dir: Path) -> None:
        self.adapter = adapter
        self.work = work_dir.resolve()
        (self.work / "plugin").mkdir(parents=True, exist_ok=True)
        (self.work / "plugin" / "kk_results.py").write_text(
            (TEMPLATES / "kk_results.py").read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
        self.name = f"kk-wb-{uuid.uuid4().hex[:8]}"
        subprocess.run(["docker", "run", "-d", "--rm", "--name", self.name, "--network", "none",
                        "-v", f"{self.work}:/work", image, "sleep", "infinity"], check=True, capture_output=True)

    def sh(self, cmd: str, timeout: int = 900) -> tuple[int, str]:
        """Run `cmd` in the container. `timeout` runs INSIDE the container and kills the whole command (a hung
        pytest included; killing `docker exec` alone would leave it running). Exit code 124 means it timed out.
        PYTHONHASHSEED is pinned: pytest lists a dict comparison's differing items in hash order, and that text is
        quoted back to the model, so an unpinned seed made the same failure read differently in every run."""
        proc = subprocess.run(["docker", "exec", "-e", "PYTHONHASHSEED=0", self.name,
                               "timeout", "-k", "10", str(timeout), "bash", "-lc", cmd],
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout + 60)
        out = proc.stdout + proc.stderr
        if proc.returncode == 124:
            out += f"\n[kaarkhana: command timed out after {timeout}s and was killed]\n"
        return proc.returncode, out

    def reset(self) -> None:
        """Back to the pristine base commit (tracked and untracked changes dropped)."""
        rc, out = self.sh("cd /repo && git reset -q && git checkout -q -- . && git clean -qfd")
        if rc != 0:
            raise RuntimeError(f"reset failed: {out[-400:]}")

    def apply(self, patch: str, name: str = "change.patch") -> tuple[bool, str]:
        (self.work / name).write_text(patch, encoding="utf-8", newline="\n")
        rc, out = self.sh(f"cd /repo && git apply --whitespace=nowarn /work/{name}")
        return rc == 0, out[-1500:]

    def put(self, repo_path: str, content: str) -> None:
        tmp = self.work / "put.tmp"
        tmp.write_text(content, encoding="utf-8", newline="\n")
        rc, out = self.sh(f"mkdir -p /repo/$(dirname {repo_path}) && cp /work/put.tmp /repo/{repo_path}")
        if rc != 0:
            raise RuntimeError(out)

    def read(self, repo_path: str) -> str:
        rc, out = self.sh(f"cat /repo/{repo_path}")
        if rc != 0:
            raise FileNotFoundError(repo_path)
        return out

    def diff(self, exclude_tests: bool = True) -> str:
        """Unified diff of the working tree against base (new files included), source only."""
        self.sh("cd /repo && git add -A -N .")
        spec = f" -- . ':(exclude){self.adapter.spec.tests_dir}'" if exclude_tests else ""
        rc, out = self.sh(f"cd /repo && git diff --no-color --no-ext-diff{spec}")
        return out if out.endswith("\n") or not out else out + "\n"

    def run_tests(self, paths: list[str] | None = None, timeout: int | None = None) -> tuple[dict[str, str], str]:
        """Run tests and return ({node_id: outcome}, tail of the pytest output).

        A feature-test file runs in seconds, so it gets FEATURE_TIMEOUT_S; the whole suite gets SUITE_TIMEOUT_S.
        A run that times out returns no outcomes, so every test in it counts as not passed (a mutant that hangs
        is killed, an implementation that hangs fails)."""
        timeout = timeout or (FEATURE_TIMEOUT_S if paths else SUITE_TIMEOUT_S)
        results = f"/work/results-{uuid.uuid4().hex[:6]}.json"
        cmd = self.adapter.test_command(paths, results, "/work/plugin")
        rc, out = self.sh(cmd, timeout=timeout)
        out = stable_output(out)
        if rc == 124:
            (self.work / Path(results).name).unlink(missing_ok=True)
            return {}, out[-6000:]
        host = self.work / Path(results).name
        outcomes = json.loads(host.read_text(encoding="utf-8")) if host.exists() else {}
        host.unlink(missing_ok=True)
        return outcomes, out[-6000:]

    def close(self) -> None:
        subprocess.run(["docker", "rm", "-f", self.name], capture_output=True)
