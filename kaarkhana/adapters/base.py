"""The repository adapter interface.

Responsibility: describe how to build, test and summarise one repository at one commit.
Boundary: returns strings and paths; never runs Docker or calls a model itself.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable

from kaarkhana.models import RepoSpec


class RepoAdapter(ABC):
    """Everything the factory needs to know about one repository."""

    spec: RepoSpec
    #: Files the verifier restores to the base commit before scoring, so an agent cannot edit the tests away.
    restore_paths: tuple[str, ...] = ()
    #: Source paths an implementer may change (anything else in a patch is rejected).
    editable_prefixes: tuple[str, ...] = ()

    @abstractmethod
    def test_command(self, paths: list[str] | None, results_path: str, plugin_dir: str) -> str:
        """Shell command (run from the repo root inside the container) that runs the tests and writes
        `{node_id: outcome}` JSON to `results_path`. `paths=None` means the whole suite."""

    @abstractmethod
    def outline(self, show: Callable[[str], str], files: list[str]) -> str:
        """A compact public-API outline of the repo at the base commit, for the ideation prompt."""

    @abstractmethod
    def conventions(self, show: Callable[[str], str]) -> str:
        """Test-writing conventions with a short real excerpt, for the test-writer prompt."""
