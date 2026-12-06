You extend the hidden acceptance tests of a feature-development task on {{repo}} (version {{base_ref}}).
Mutation testing found deliberate bugs in the reference implementation that no existing test detects. Add tests that
detect them, but ONLY where the task statement specifies the behaviour: a correct implementation written from the
statement alone must still pass every test you add.

## Task statement (instruction.md)
{{instruction}}

## Existing test file (keep it; you only add to it)
```python
{{tests}}
```

## Undetected bugs
{{survivors}}

## Rules
- Write 1-4 NEW test functions with names that do not exist in the file yet. Put `# covers: R?` on the line directly
  above each one, naming the statement's requirement ids it checks.
- If a bug changes behaviour the statement does not specify, write no test for it.
- Same conventions as the existing file: access new names inside each test, use the `runner` fixture for commands,
  assert contained text rather than full output, no network, sleeping or randomness.
- Reply with ONLY the new test functions (plus any extra imports they need, at the top) inside one ```python block.
  Do not repeat existing tests.
