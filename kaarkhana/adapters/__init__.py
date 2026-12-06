"""Repository adapters: everything repo-specific lives here, so the factory itself stays repo-agnostic.

Implemented: click (Python, pytest). The interface is `RepoAdapter`; zod (vitest) and jsoncpp (ctest) are roadmap.
"""

from __future__ import annotations

from kaarkhana.adapters.base import RepoAdapter
from kaarkhana.adapters.click import ClickAdapter

ADAPTERS: dict[str, type[RepoAdapter]] = {"click": ClickAdapter}


def get_adapter(key: str) -> RepoAdapter:
    try:
        return ADAPTERS[key]()
    except KeyError as exc:
        raise SystemExit(f"unknown repo '{key}'; available: {', '.join(sorted(ADAPTERS))}") from exc
