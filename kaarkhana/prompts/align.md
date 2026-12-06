You are auditing a hidden test suite for FAIRNESS, the way SWE-bench Verified's annotators did: a task is unfair if
its tests check behaviour that the task statement does not specify (a correct implementation could fail), and
incomplete if a stated requirement is never tested.

## Task statement (all the coding agent sees)
{{instruction}}

## Hidden tests
```python
{{tests}}
```

Judge each test function on its own. A test is:
- "aligned": every assertion follows from the requirement ids in its `# covers:` comment (or from the statement).
- "overreach": it asserts something the statement does not specify (exact unquoted wording, layout, private names,
  an exception type or exit code the statement does not give, an order or format left open by the statement).
- "wrong": it contradicts the statement.

Then list each requirement id and whether at least one aligned test covers it.

Reply with JSON only:
```json
{"tests": [{"name": "test_x", "covers": ["R1"], "verdict": "aligned|overreach|wrong", "reason": "one sentence"}],
 "requirements": [{"id": "R1", "covered": true}],
 "fix": "one paragraph of concrete instructions for the test writer, or empty if everything is aligned"}
```
