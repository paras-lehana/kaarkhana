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
- `runs/<id>/report.html` evidence page per run; `python -m kaarkhana validate` runs the Harbor nop/oracle matrix.
