"""Prompt templates live as markdown files in kaarkhana/prompts; `{{name}}` placeholders are filled here.

Responsibility: load and fill prompt templates. Boundary: no model calls.
"""

from __future__ import annotations

import re
from pathlib import Path

PROMPTS = Path(__file__).parent / "prompts"
_PLACEHOLDER = re.compile(r"\{\{([a-z_]+)\}\}")


def render(name: str, **values: str) -> str:
    """Fill every `{{key}}` in ONE pass over the template. Inserted values are never rescanned, so source code that
    contains braces (click's f-strings have `{{...}}`) or text that looks like a placeholder is inserted verbatim."""
    text = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    missing = sorted({k for k in _PLACEHOLDER.findall(text) if k not in values})
    if missing:
        raise KeyError(f"prompt {name}: unfilled placeholders {missing}")
    return _PLACEHOLDER.sub(lambda m: values[m.group(1)], text)
