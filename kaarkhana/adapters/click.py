"""Adapter for pallets/click (Python, pytest).

Responsibility: pin click at release 8.5.1, render its Docker environment, its test command and its API outline.
Boundary: no I/O; file contents arrive through the `show` callable.
"""

from __future__ import annotations

import ast
from collections.abc import Callable

from kaarkhana.adapters.base import RepoAdapter
from kaarkhana.models import RepoSpec

BASE_COMMIT = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"  # tag 8.5.1, released 2026-11-09
PYTEST_PIN = "9.0.2"  # the version in click's own uv.lock at this commit

DOCKERFILE = f"""FROM python:3.12-slim
# git: the verifier restores test files from history; less: click's pager tests need a real pager.
RUN apt-get update && apt-get install -y --no-install-recommends git less \\
 && rm -rf /var/lib/apt/lists/*
WORKDIR /repo
# Depth-1 fetch of the base commit only, then drop the remote: the solver sees no future history.
RUN git init -q . \\
 && git remote add origin https://github.com/pallets/click.git \\
 && git fetch -q --depth 1 origin {BASE_COMMIT} \\
 && git checkout -q FETCH_HEAD \\
 && git remote remove origin
RUN pip install --no-cache-dir -e . "pytest=={PYTEST_PIN}"
ENV PYTHONDONTWRITEBYTECODE=1
"""

OUTLINE_MODULES = (
    "core.py",
    "types.py",
    "decorators.py",
    "termui.py",
    "formatting.py",
    "testing.py",
    "utils.py",
    "exceptions.py",
    "shell_completion.py",
    "globals.py",
    "parser.py",
)


def _signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = ast.unparse(node.args)
    ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    return f"{node.name}({args}){ret}"


def _first_line(node: ast.AST) -> str:
    doc = ast.get_docstring(node) if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)) else None
    return (doc or "").strip().splitlines()[0][:110] if doc else ""


class ClickAdapter(RepoAdapter):
    """pallets/click at 8.5.1."""

    restore_paths = ("tests", "pyproject.toml")
    editable_prefixes = ("src/click/", "docs/", "CHANGES.md")

    def __init__(self) -> None:
        self.spec = RepoSpec(
            key="click",
            slug="pallets/click",
            repo_url="https://github.com/pallets/click",
            base_commit=BASE_COMMIT,
            base_ref="8.5.1",
            license="BSD-3-Clause",
            language="python",
            test_framework="pytest",
            source_dir="src/click",
            tests_dir="tests",
            dockerfile=DOCKERFILE,
            image_tag=f"kaarkhana/click:{BASE_COMMIT[:12]}",
        )

    def test_command(self, paths: list[str] | None, results_path: str, plugin_dir: str) -> str:
        targets = " ".join(paths) if paths else "tests/"
        return (
            f"cd /repo && KK_RESULTS={results_path} PYTHONPATH={plugin_dir} "
            f"python -m pytest -p kk_results -p no:cacheprovider -q --color=no --tb=short -m 'not stress' {targets}"
        )

    def outline(self, show: Callable[[str], str], files: list[str]) -> str:
        """Module docstrings, classes with public methods and public functions, with signatures."""
        out: list[str] = []
        init = show("src/click/__init__.py")
        exported = sorted({a.asname or a.name for n in ast.parse(init).body if isinstance(n, ast.ImportFrom)
                           for a in n.names if not (a.asname or a.name).startswith("_")})
        out.append("Exported from `click`: " + ", ".join(exported))
        for mod in OUTLINE_MODULES:
            path = f"src/click/{mod}"
            if path not in files:
                continue
            tree = ast.parse(show(path))
            out.append(f"\n## {path} - {_first_line(tree)}")
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                    out.append(f"def {_signature(node)}  # {_first_line(node)}")
                elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                    bases = ", ".join(ast.unparse(b) for b in node.bases)
                    out.append(f"class {node.name}({bases})  # {_first_line(node)}")
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef) and (
                            not item.name.startswith("_") or item.name == "__init__"
                        ):
                            out.append(f"    def {_signature(item)}")
        return "\n".join(out)

    def conventions(self, show: Callable[[str], str]) -> str:
        conftest = show("tests/conftest.py")
        sample = "\n".join(show("tests/test_options.py").splitlines()[:45])
        return (
            "pytest; fixture `runner` (a click.testing.CliRunner) is defined in tests/conftest.py.\n"
            "pyproject sets filterwarnings=error: any warning raised in a test fails it.\n"
            "Invoke commands with `result = runner.invoke(cli, [...])` and assert on result.exit_code, "
            "result.output / result.stdout, or on the value the command received.\n\n"
            f"### tests/conftest.py\n```python\n{conftest[:2500]}\n```\n\n"
            f"### tests/test_options.py (first lines)\n```python\n{sample}\n```"
        )
