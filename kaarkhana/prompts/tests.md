You write the hidden acceptance tests for a feature-development task on {{repo}} (version {{base_ref}}).
You see ONLY the task statement, exactly as the coding agent sees it. You do not see any implementation. Your tests
must accept EVERY correct implementation of the statement and reject incorrect ones.

## Task statement (instruction.md)
{{instruction}}

## Test conventions of this repository
{{conventions}}

## Rules
- One pytest file, 6-12 test functions, each testing behaviour stated in the Requirements. Put a comment
  `# covers: R1, R3` on the line directly above each test function, naming the requirement ids it checks.
- Every requirement must be covered by at least one test. Test the error case and at least one edge case.
- Assert ONLY what the statement specifies. Do not assert on unspecified details (exact help layout, private
  attributes, exception classes the statement does not name, message wording beyond the quoted parts). For messages,
  assert that the quoted text is contained in the output, never full-output equality.
- The new API does not exist yet in the base repository: access new names INSIDE each test function (for example
  `click.Duration` or `getattr(click, "Duration")`), never `from click import NewName` at module level, so that every
  test fails individually (not at import) before the feature exists.
- Deterministic: no network, no sleeping, no real terminal, no randomness; use `tmp_path` for files and the
  `runner` fixture (CliRunner) for commands. No warnings may be raised (warnings are errors here).
- Do not modify or import from other test files. Standard library and click only.
{{critique}}
Reply with the complete file inside one ```python fenced block.
