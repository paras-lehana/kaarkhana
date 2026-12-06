"""Host-side mirror of the target repository: read files at the base commit, search upstream for novelty.

Responsibility: one full git clone per repo under the cache dir; read-only queries by commit.
Boundary: never modifies the working tree; Docker and tests live in workbench.py.
"""

from __future__ import annotations

import io
import re
import subprocess
import tokenize
from functools import lru_cache
from pathlib import Path

from kaarkhana.models import RepoSpec


class RepoMirror:
    def __init__(self, spec: RepoSpec, cache_dir: Path, upstream: str = "") -> None:
        """`upstream` pins the commit the novelty search reads (a replay passes the recorded one); default: the
        upstream default branch as fetched now."""
        self.spec = spec
        self.path = cache_dir / "repos" / spec.key
        if not (self.path / ".git").exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._git_root("clone", "-q", spec.repo_url + ".git", str(self.path))
        else:
            self.git("fetch", "-q", "origin")
        self.upstream = self.git("rev-parse", upstream or "origin/HEAD").strip()

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.path), *args], check=True, capture_output=True,
                              text=True, encoding="utf-8").stdout

    @staticmethod
    def _git_root(*args: str) -> None:
        subprocess.run(["git", *args], check=True, capture_output=True)

    @lru_cache(maxsize=256)  # noqa: B019 - one mirror per run; bounded
    def show(self, path: str, ref: str | None = None) -> str:
        """File content at the base commit (or another ref)."""
        return self.git("show", f"{ref or self.spec.base_commit}:{path}")

    def files(self, ref: str | None = None) -> list[str]:
        return self.git("ls-tree", "-r", "--name-only", ref or self.spec.base_commit).splitlines()

    def grep(self, term: str, ref: str, paths: tuple[str, ...]) -> list[str]:
        """Whole-word, case-sensitive search for `term` as a code identifier in `paths` at `ref`.

        In Python files only NAME tokens count, so a word inside a string, docstring or comment ("Option requires
        an argument") is not a hit; other files fall back to the plain whole-word match. Returns up to 5
        'path:line: text' hits.
        """
        proc = subprocess.run(["git", "-C", str(self.path), "grep", "-l", "-w", "-F", "-e", term, ref, "--", *paths],
                              capture_output=True, text=True, encoding="utf-8")
        hits: list[str] = []
        for entry in proc.stdout.splitlines():
            path = entry.split(":", 1)[1] if entry.startswith(ref + ":") else entry
            hits.extend(_identifier_hits(self.show(path, ref), term, path))
            if len(hits) >= 5:
                break
        return hits[:5]


def _identifier_hits(source: str, term: str, path: str) -> list[str]:
    lines = source.splitlines()
    if not path.endswith(".py"):
        pat = re.compile(rf"\b{re.escape(term)}\b")
        return [f"{path}:{i}: {ln.strip()}" for i, ln in enumerate(lines, 1) if pat.search(ln)]
    rows: set[int] = set()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type == tokenize.NAME and tok.string == term:
                rows.add(tok.start[0])
    except (tokenize.TokenError, SyntaxError):  # unparsable file: be conservative and count every textual hit
        pat = re.compile(rf"\b{re.escape(term)}\b")
        rows = {i for i, ln in enumerate(lines, 1) if pat.search(ln)}
    return [f"{path}:{i}: {lines[i - 1].strip()}" for i in sorted(rows)]
