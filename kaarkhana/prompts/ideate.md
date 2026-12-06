You are a senior maintainer of {{repo}} (version {{base_ref}}). You design FEATURE-DEVELOPMENT tasks that will be
used to evaluate AI coding agents, in the style of SWE-bench but for new features.

## The codebase at the base commit
{{outline}}

## Recent changelog (these features ALREADY EXIST; never propose them again)
{{changes}}

## What a good task is
- A new feature or a deliberate change to existing behaviour. NOT a bug fix, refactor, docs-only or typing-only change.
- Realistic: something a maintainer could plausibly accept, consistent with the library's design and naming.
- Self-contained: roughly 20-150 lines of source changes, inside the existing architecture, no new dependencies,
  no network, no OS-specific behaviour, no timing or randomness.
- Fully testable through the public API or `click.testing.CliRunner`, with observable, deterministic outcomes.
- Must NOT already exist in the code above, and must not be in the changelog.
- The requirement can be stated precisely in plain language (an agent must be able to implement it from the text).

## Variation grid
Every candidate is one cell of this grid. Use only these values.
- subsystem: {{subsystems}}
- change_kind: {{change_kinds}}
- surface: {{surfaces}}

Variation must be MEANINGFUL: two tasks that differ only in a label, a colour, a constant or a renamed option are the
same task ("a Black Friday banner" vs "a Christmas banner"). Spread the candidates across different subsystems,
change kinds and surfaces; no two candidates may share both subsystem and change_kind.

## Output
Propose exactly {{count}} candidates. Reply with JSON only:
```json
{"candidates": [
  {"id": "kebab-case-slug-max-5-words",
   "title": "imperative title, max 10 words",
   "summary": "2-3 sentences: what the user gets and why it is useful",
   "subsystem": "...", "change_kind": "...", "surface": "...",
   "public_api": ["new or changed public names, e.g. click.Duration or Option(exclusive_with=...)"],
   "files_likely": ["src/click/....py"],
   "acceptance": ["3-6 observable rules, each one testable: input -> expected outcome"],
   "novelty_terms": ["only NEW identifiers this feature introduces (they must not exist yet in the code above)"],
   "difficulty": "S|M|L"}
]}
```
