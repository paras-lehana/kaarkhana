"""Text handling that the first real run broke: nested fences in statements, and novelty hits inside strings."""

from kaarkhana.llm import extract_block
from kaarkhana.repo import _identifier_hits

STATEMENT_REPLY = """Here it is.
```markdown
# Title

## Examples
```python
@cli.command()
def hello():
    return "world"
```
Output:
```
Command 'hello' returned: world
```

## Out of scope
- nothing else
```
"""


def test_markdown_block_keeps_nested_examples():
    body = extract_block(STATEMENT_REPLY, "markdown")
    assert "## Out of scope" in body
    assert body.startswith("# Title")
    assert not body.rstrip().endswith("```markdown")


def test_python_block_stops_at_first_fence():
    reply = "```python\nx = 1\n```\nand\n```python\ny = 2\n```\n"
    assert extract_block(reply, "python") == "x = 1\n"


def test_block_without_fence_returns_text():
    assert extract_block("plain", "python") == "plain\n"


SOURCE = '''
def f(nargs):
    """This option requires a value."""
    raise ValueError("Option requires an argument.")  # requires
requires = 3
'''


def test_identifier_hits_ignore_strings_and_comments():
    hits = _identifier_hits(SOURCE, "requires", "src/click/parser.py")
    assert hits == ["src/click/parser.py:5: requires = 3"]


def test_identifier_hits_none_when_only_in_strings():
    assert _identifier_hits(SOURCE.replace("requires = 3", "x = 3"), "requires", "a.py") == []


def test_identifier_hits_plain_match_for_non_python():
    assert _identifier_hits("a requires b\nc", "requires", "CHANGES.md") == ["CHANGES.md:1: a requires b"]


def test_render_inserts_braces_verbatim_and_never_rescans():
    from kaarkhana.prompting import render

    code = 'msg = f"{{{choices_str}}}"  # {{tests}}'
    out = render("augment", repo="r", base_ref="1", instruction="I", tests=code, survivors="S")
    assert code in out and "{{tests}}" in out  # the value's own braces stay as written


def test_render_reports_missing_placeholders():
    import pytest

    from kaarkhana.prompting import render

    with pytest.raises(KeyError, match="survivors"):
        render("augment", repo="r", base_ref="1", instruction="I", tests="T")


def test_g2_rejects_thinking_aloud_but_not_quoted_prompts():
    from kaarkhana.stages.author import undecided_requirements

    md = ("## Requirements\n"
          "R1. `confirm()` accepts `timeout`.\n"
          "R2. The prompt shows \"Proceed? [y/N]\" before reading input.\n"
          "R3. If default is None it returns None (wait, what should happen? Let's specify).\n"
          "R4. On timeout it returns None or raises `Abort`.\n"
          "## Examples\nWhy? Because.\n")
    bad = undecided_requirements(md)
    assert [b.split()[0] for b in bad] == ["R3", "R4"]


def test_g1_flags_nondeterministic_features():
    from kaarkhana.models import Candidate
    from kaarkhana.stages.ideate import nondeterministic_terms

    timed = Candidate.from_dict({"id": "x", "title": "Add timeout to confirm", "summary": "s", "subsystem": "termui",
                                 "change_kind": "new_api", "surface": "interactive_prompt", "public_api": [],
                                 "files_likely": [], "acceptance": ["waits then returns default"]})
    assert nondeterministic_terms(timed) == ["timeout"]
    timed.title, timed.summary = "Add hex colour type", "parses #rrggbb"
    assert nondeterministic_terms(timed) == []


def test_requirements_are_normalised_to_ids():
    from kaarkhana.stages.author import normalize_requirements, requirement_ids

    md = ("# T\n\n## Requirements\n1. R1: first.\n2.  **Data type**: second.\n3) third.\n\n## Examples\n"
          "1. an example stays numbered\n")
    out = normalize_requirements(md)
    assert requirement_ids(out) == ["R1", "R2", "R3"]
    assert "R1: first." in out and "R2. **Data type**: second." in out
    assert "1. an example stays numbered" in out


def test_align_gate_accepts_a_bare_list_reply():
    from kaarkhana.stages.author import align_gate

    class FakeLLM:
        def chat(self, role, messages, **kw):
            class R:
                text = '[{"name": "test_a", "verdict": "aligned"}]'
                model = "fake"
            return R()

    gate, critique = align_gate(FakeLLM(), "## Requirements\nR1. x\n", "def test_a(): pass\n")
    assert gate.passed and critique == ""
