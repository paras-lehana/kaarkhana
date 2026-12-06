# Changelog

## 0.1.0 (2026-12-06)

First release, for the Innodata AI Hackathon 2026 (Track 1, Coding Task Factory).

- Factory for pallets/click 8.5.1: profile, ideate, select, statement, tests, implement, package (P0-P6) with nine
  gates (G1-G9) and bounded critique loops.
- Verifier shipped in every task: restores tests, runs the whole suite once, scores with the pass_to_pass /
  fail_to_pass rule.
- G7 mutation testing with verified test augmentation; G1 novelty with a determinism screen; G2 rejects undecided
  requirements.
- Model transport: Gemini API free tier through the OpenAI-compatible endpoint, strongest models for writing and lite
  models for the fairness judge, 429 bodies read (per-minute vs per-day), record/replay cassette with a masked lookup
  for volatile test-runner output, `--upstream` to pin the novelty search.
- Packages are a pure function of their content (no timings), so a replayed run packages byte for byte.
- Selection waves (`--waves`): when too few tasks pass, a later wave builds ideas that only clashed with rejected
  tasks; `replay` reruns a recorded run offline and compares every package byte for byte.
- The implementer is judged on the container's files: a stray edit block that did not apply no longer rejects a task
  whose feature tests pass. Commands run under `timeout` inside the container; a hanging mutant counts as killed.
- G7 mutates exactly the code rows of the tokenised patched file, adds statement deletion, and fails a patch with no
  valid mutant (one task had passed with zero).
- Deterministic prompts: test-runner output is masked inside the workbench before it is cut or quoted; a record run
  stores every answer it served under the request's own key; replay is exact-only.
- History events lose their wall-clock seconds in the package too (the strict replay found the last one);
  `python -m kaarkhana package` rebuilds a run's shipped packages from its draft records, with no model or Docker.
- Workbench commands pin `PYTHONHASHSEED=0` (pytest printed dict differences in hash order, so the same failure read
  differently per run); record mode's look-alike lookup skips pytest's `E` detail lines and prefers the newest answer.
- `runs/<id>/report.html` evidence page per run; `python -m kaarkhana validate` runs the Harbor nop/oracle matrix.
