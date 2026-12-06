You write the task statement for a feature-development task on {{repo}} (version {{base_ref}}). The statement is the
ONLY thing an AI coding agent will see: it gets this text and the repository, nothing else. A hidden test suite will
check the agent's work, so every behaviour the tests check must be stated here, precisely and unambiguously.

## The feature
{{candidate}}

## Relevant existing source (for your understanding only; do not quote implementation code)
{{context}}

## Write `instruction.md` with exactly these sections
# <Title>

## Context
One short paragraph: who needs this and why.

## Requirements
One line per requirement, each starting with its id: `R1. ...`, `R2. ...` (no other numbering, no bold labels).
Each requirement is one observable behaviour: given an input or call, what happens. State exact
names, signatures, defaults, return values, exit codes, and the exact wording of any message the user sees whenever
it matters (for example: `exits with code 2 and the error message contains "must be a positive duration"`).
Cover the normal case, edge cases and the error case. 4-8 requirements.

## Public API
The exact public names and signatures to add or change, and where they are importable from (for example
`click.Duration`, also exported from `click/__init__.py`). Do not name private helpers or internal file layouts beyond
what a user of the library sees.

## Examples
1-3 short usage examples (Python code using the public API, and the expected result).

## Out of scope
What the agent must NOT change.

## Constraints
- Existing behaviour and existing tests must keep working.
- No new dependencies.

Rules: never include the implementation; never mention tests, hidden tests or grading; keep it under 700 words.
You DECIDE every behaviour before writing. Each requirement states exactly one outcome: no questions, no "or" between
alternative outcomes, no reasoning or second thoughts in the text. If the feature card leaves something open, pick the
simplest behaviour consistent with the library and state it as fact.
Reply with the markdown only, inside one ```markdown fenced block.
