"""Responsibility: write one TaskDraft as a Harbor 0.25 task directory (LF-only, UTF-8) with a sha256 manifest.
Boundary: pure file output from data already gathered; no Docker, no model calls, no gate decisions.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tomllib
from pathlib import Path, PurePosixPath
from string import Template
from typing import Any

from kaarkhana.adapters.base import RepoAdapter
from kaarkhana.models import RepoSpec, TaskDraft

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"
RESULTS_PATH = "/logs/verifier/results.json"
PLUGIN_DIR = "/tests"
MANIFEST = "manifest.sha256"
TASK_ORG = "kaarkhana"
# Paths spliced into test.sh must be plain repo-relative paths: no spaces, quotes or shell syntax.
_SAFE_PATH = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*$")
_SAFE_SHA = re.compile(r"^[0-9a-f]{40}$")
_TOML_ESCAPES = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f", "\r": "\\r"}


# ---------------------------------------------------------------- TOML


def toml_str(value: str) -> str:
    """A TOML basic string with backslash, quote and control characters escaped."""
    out = []
    for ch in value:
        if ch in _TOML_ESCAPES:
            out.append(_TOML_ESCAPES[ch])
        elif ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append(f"\\u{ord(ch):04X}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(toml_value(v) for v in value) + "]"
    return toml_str(str(value))


def toml_table(name: str | None, rows: dict[str, Any]) -> str:
    head = [f"[{name}]"] if name else []
    return "\n".join(head + [f"{key} = {toml_value(val)}" for key, val in rows.items()]) + "\n"


def task_toml(draft: TaskDraft, repo: RepoSpec) -> str:
    c = draft.candidate
    keywords = list(dict.fromkeys(k for k in (repo.key, repo.language, c.subsystem, c.change_kind, c.surface) if k))
    tables = [
        toml_table(None, {"schema_version": "1.4", "base_commit": repo.base_commit}),
        toml_table("task", {"name": f"{TASK_ORG}/{draft.task_name}", "version": "1.0.0",
                            "description": c.title, "keywords": keywords}),
        toml_table("metadata", {
            "repo": repo.slug, "repo_url": repo.repo_url, "base_commit": repo.base_commit, "base_ref": repo.base_ref,
            "license": repo.license, "language": repo.language, "test_framework": repo.test_framework,
            "subsystem": c.subsystem, "change_kind": c.change_kind, "surface": c.surface, "difficulty": c.difficulty,
            "generator": "kaarkhana", "f2p_count": len(set(draft.f2p)), "p2p_count": len(set(draft.p2p)),
        }),
        toml_table("verifier", {"timeout_sec": 900.0}),  # no environment_mode: shared verifier (harbor-spec G2)
        toml_table("agent", {"timeout_sec": 1800.0}),
        toml_table("environment", {"build_timeout_sec": 1800.0, "cpus": 2, "memory_mb": 4096}),
    ]
    return "\n".join(tables)


def check_toml(text: str, repo: RepoSpec) -> None:
    data = tomllib.loads(text)
    if data.get("base_commit") != repo.base_commit or data["metadata"].get("base_commit") != repo.base_commit:
        raise ValueError("task.toml lost base_commit")
    if "environment_mode" in data.get("verifier", {}):
        raise ValueError("task.toml must keep the shared verifier")


# ---------------------------------------------------------------- content


def _template(name: str) -> str:
    return (TEMPLATES / name).read_text(encoding="utf-8")


def _safe_path(path: str, what: str) -> str:
    pure = PurePosixPath(path)
    if not _SAFE_PATH.match(path) or pure.is_absolute() or ".." in pure.parts:
        raise ValueError(f"unsafe {what}: {path!r}")
    return path


def render_test_sh(draft: TaskDraft, repo: RepoSpec, adapter: RepoAdapter) -> str:
    if not _SAFE_SHA.match(repo.base_commit):
        raise ValueError(f"base_commit must be a full sha: {repo.base_commit!r}")
    restore = [_safe_path(p, "restore path") for p in adapter.restore_paths]
    if not restore:
        raise ValueError("adapter.restore_paths is empty")
    return Template(_template("test.sh")).substitute(
        BASE_COMMIT=repo.base_commit,
        RESTORE_PATHS=" ".join(restore),
        TEST_FILE=_safe_path(draft.test_path, "test_path"),
        TEST_COMMAND=adapter.test_command(None, RESULTS_PATH, PLUGIN_DIR),
    )


def _ids_json(ids: list[str]) -> str:
    return json.dumps(sorted(set(ids)), indent=1, ensure_ascii=False) + "\n"


def _evidence_json(draft: TaskDraft, repo: RepoSpec, evidence: dict[str, Any] | None) -> str:
    doc = {
        "task_name": draft.task_name,
        "status": draft.status,
        "repo": {"slug": repo.slug, "base_commit": repo.base_commit, "base_ref": repo.base_ref},
        "candidate": draft.candidate.to_dict(),
        # Wall-clock seconds stay in runs/<id>/drafts: a package must be a pure function of its content, so a
        # replayed run packages byte for byte.
        "gates": {name: {k: v for k, v in gate.to_dict().items() if k != "seconds"}
                  for name, gate in draft.gates.items()},
        "fail_to_pass": sorted(set(draft.f2p)),
        "pass_to_pass_count": len(set(draft.p2p)),
        "history": [{k: v for k, v in event.items() if k != "seconds"} for event in draft.history],
        "evidence": evidence or {},
    }
    return json.dumps(doc, indent=2, ensure_ascii=False, default=str) + "\n"


def _with_newline(text: str) -> str:
    return text if text.endswith("\n") else text + "\n"


def package_files(draft: TaskDraft, repo: RepoSpec, adapter: RepoAdapter,
                  evidence: dict[str, Any] | None) -> dict[str, str]:
    """Every file of the package, keyed by its POSIX path relative to the task directory."""
    feature = PurePosixPath(_safe_path(draft.test_path, "test_path")).name
    toml_text = task_toml(draft, repo)
    check_toml(toml_text, repo)
    return {
        "instruction.md": _with_newline(draft.instruction_md),
        "task.toml": toml_text,
        "environment/Dockerfile": _with_newline(repo.dockerfile),
        "solution/solve.sh": _template("solve.sh"),
        "solution/solution.patch": _with_newline(draft.patch),
        "tests/test.sh": render_test_sh(draft, repo, adapter),
        "tests/score.py": _template("score.py"),
        "tests/kk_results.py": _template("kk_results.py"),
        f"tests/feature/{feature}": _with_newline(draft.test_code),
        "tests/fail_to_pass.json": _ids_json(draft.f2p),
        "tests/pass_to_pass.json": _ids_json(draft.p2p),
        "evidence.json": _evidence_json(draft, repo, evidence),
    }


def validate_draft(draft: TaskDraft) -> None:
    if not draft.f2p:
        raise ValueError(f"{draft.task_name}: no fail_to_pass tests (oracle could never score 1.0)")
    overlap = set(draft.f2p) & set(draft.p2p)
    if overlap:
        raise ValueError(f"{draft.task_name}: ids in both F2P and P2P: {sorted(overlap)[:5]}")
    if not draft.patch.strip():
        raise ValueError(f"{draft.task_name}: empty solution patch")


# ---------------------------------------------------------------- disk


def write_text_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lf = text.replace("\r\n", "\n").replace("\r", "\n")
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(lf)


def manifest_text(task_dir: Path) -> str:
    """`sha256sum -c` compatible lines for every file except the manifest, sorted by POSIX path."""
    lines = []
    for path in sorted(task_dir.rglob("*"), key=lambda p: p.relative_to(task_dir).as_posix()):
        rel = path.relative_to(task_dir).as_posix()
        if path.is_file() and rel != MANIFEST:
            lines.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {rel}")
    return "\n".join(lines) + "\n"


def write_task_package(draft: TaskDraft, repo: RepoSpec, adapter: RepoAdapter, out_root: Path,
                       evidence: dict[str, Any] | None = None) -> Path:
    """Write `out_root/<task_name>/` from scratch and return its path."""
    validate_draft(draft)
    files = package_files(draft, repo, adapter, evidence)
    task_dir = Path(out_root) / draft.task_name
    if task_dir.exists():
        shutil.rmtree(task_dir)
    task_dir.mkdir(parents=True)
    for rel, text in files.items():
        write_text_lf(task_dir / rel, text)
    write_text_lf(task_dir / MANIFEST, manifest_text(task_dir))
    return task_dir
