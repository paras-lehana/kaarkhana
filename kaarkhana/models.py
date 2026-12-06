"""Shared data contracts for every Kaarkhana stage.

Responsibility: the typed records passed between stages (repo, candidate, task draft, gate result).
Boundary: plain data only; no I/O, no Docker, no model calls.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

# Variation grid (plan section 5). A task is one cell: (subsystem, change_kind, surface).
SUBSYSTEMS = (
    "types",
    "options",
    "arguments",
    "commands",
    "context",
    "help",
    "termui",
    "testing",
    "completion",
    "utils",
)
CHANGE_KINDS = (
    "new_param_type",
    "validation_rule",
    "new_attribute",
    "new_api",
    "output_format",
    "cross_param_interaction",
    "error_behaviour",
)
SURFACES = ("cli_parsing", "help_text", "interactive_prompt", "python_api", "test_harness", "environment")


@dataclass(frozen=True)
class RepoSpec:
    """A target repository pinned at one commit, plus how to build and test it."""

    key: str  # short id, e.g. "click"
    slug: str  # "pallets/click"
    repo_url: str
    base_commit: str  # full 40-char sha
    base_ref: str  # human label, e.g. "8.5.1"
    license: str
    language: str
    test_framework: str
    source_dir: str  # e.g. "src/click"
    tests_dir: str  # e.g. "tests"
    dockerfile: str  # rendered environment/Dockerfile
    image_tag: str  # docker tag for the base environment

    def feature_test_path(self, slug: str) -> str:
        """Repo-relative path of the new feature test file for a task."""
        return f"{self.tests_dir}/test_kk_{slug.replace('-', '_')}.py"


@dataclass
class Candidate:
    """A feature idea proposed by the ideation stage, placed on the variation grid."""

    id: str
    title: str
    summary: str
    subsystem: str
    change_kind: str
    surface: str
    public_api: list[str]
    files_likely: list[str]
    acceptance: list[str]
    novelty_terms: list[str]
    difficulty: str = "M"

    @property
    def cell(self) -> tuple[str, str, str]:
        return (self.subsystem, self.change_kind, self.surface)

    @staticmethod
    def from_dict(d: dict[str, Any]) -> Candidate:
        def lst(key: str) -> list[str]:
            v = d.get(key) or []
            return [str(x) for x in v] if isinstance(v, list) else [str(v)]

        return Candidate(
            id=str(d.get("id") or d.get("title", "task")).strip(),
            title=str(d.get("title", "")).strip(),
            summary=str(d.get("summary", "")).strip(),
            subsystem=str(d.get("subsystem", "")).strip(),
            change_kind=str(d.get("change_kind", "")).strip(),
            surface=str(d.get("surface", "")).strip(),
            public_api=lst("public_api"),
            files_likely=lst("files_likely"),
            acceptance=lst("acceptance"),
            novelty_terms=lst("novelty_terms"),
            difficulty=str(d.get("difficulty", "M")),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GateResult:
    """Outcome of one guard. `details` is the evidence written into the package."""

    name: str
    passed: bool
    details: dict[str, Any] = field(default_factory=dict)
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TaskDraft:
    """A task moving through the factory; becomes a Harbor package when every gate passes."""

    slug: str  # kebab-case, e.g. "duration-param-type"
    candidate: Candidate
    instruction_md: str = ""
    test_path: str = ""  # repo-relative, e.g. tests/test_kk_duration_param_type.py
    test_code: str = ""
    patch: str = ""  # unified diff of source changes only (no tests)
    f2p: list[str] = field(default_factory=list)  # pytest node ids
    p2p: list[str] = field(default_factory=list)
    gates: dict[str, GateResult] = field(default_factory=dict)
    history: list[dict[str, Any]] = field(default_factory=list)  # every version and critique, in order
    status: str = "drafting"  # drafting | shipped | rejected
    repo_key: str = "click"

    @property
    def task_name(self) -> str:
        return f"{self.repo_key}-{self.slug}"

    def log(self, stage: str, event: str, **data: Any) -> None:
        self.history.append({"stage": stage, "event": event, **data})
        if PROGRESS is not None:
            brief = {k: v for k, v in data.items() if k in ("attempt", "passed", "rounds", "kill_rate", "status",
                                                            "reason", "problems", "f2p", "failing")}
            if isinstance(brief.get("f2p"), list):
                brief["f2p"] = len(brief["f2p"])
            PROGRESS(f"  {self.task_name}: {stage}/{event} " + " ".join(f"{k}={str(v)[:140]}" for k, v in brief.items()))


PROGRESS: Callable[[str], None] | None = None  # set by the CLI to stream factory progress to the log
