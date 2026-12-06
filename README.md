# Kaarkhana (कारख़ाना, "factory")

**A guarded coding-task factory: point it at a repository and a commit, and it ships SWE-bench-style
[Harbor](https://github.com/harbor-framework/harbor) task packages that have already passed nine gates, with the
evidence for every gate inside the package.**

Built for the Innodata AI Hackathon 2026, Track 1 (Coding Task Factory), on
[pallets/click](https://github.com/pallets/click) at release **8.5.1**
(`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`).

**Demo video (2 min):** [the factory running end to end, the evidence page and the Harbor matrix](https://upload.lehana.in/s/VUXeMdzTWxJTAGba1jujrw/kaarkhana-guarded-coding-task-factory-innodata-a.mp4)

## Results: the sample run on click 8.5.1

- **18** ideas proposed; **1** rejected by G1; **13** built; **6** passed every gate and were packaged.
- Harbor 0.25 on every shipped task: **6/6** with `nop` = 0.0 and `oracle` = 1.0 ([matrix](evidence/harbor-matrix.md)).
- Replayed offline with no API key from the recorded model exchanges: **6/6** packages byte-identical ([replay log](evidence/replay.log)).
- Every rejected task keeps the gate and the reason: [evidence page](evidence/report.html), [per-task histories](runs/sample/drafts/).

| Task | Variation cell (subsystem · change · surface) | fail→pass tests | mutants caught | Harbor nop / oracle |
|---|---|---|---|---|
| [`click-command-fallback-handler`](tasks/click-command-fallback-handler/instruction.md) | commands · error_behaviour · cli_parsing | 4 | 9/12 | 0.0 / 1.0 |
| [`click-context-cleanup-callbacks`](tasks/click-context-cleanup-callbacks/instruction.md) | context · cross_param_interaction · python_api | 4 | 12/12 | 0.0 / 1.0 |
| [`click-duration-param-type`](tasks/click-duration-param-type/instruction.md) | types · new_param_type · cli_parsing | 8 | 11/12 | 0.0 / 1.0 |
| [`click-echo-table-formatting`](tasks/click-echo-table-formatting/instruction.md) | utils · new_api · python_api | 8 | 12/12 | 0.0 / 1.0 |
| [`click-help-option-groups`](tasks/click-help-option-groups/instruction.md) | help · output_format · help_text | 4 | 12/12 | 0.0 / 1.0 |
| [`click-shell-completion-grouping`](tasks/click-shell-completion-grouping/instruction.md) | completion · validation_rule · environment | 6 | 10/12 | 0.0 / 1.0 |

Rejected on the line (kept as failure cases):

- `click-argument-nargs-bounds`: G4/G5: no implementation passed all feature tests without regressions; still failing ['test_max_args_validation', 'test_min_and_max_args_range', 'test_min_args_validation', 'test_validation_runs_after_option_parsing']
- `click-cli-runner-prompt-input`: G4/G5: no implementation passed all feature tests without regressions; the feature tests pass but existing tests broke: ['tests/test_termui.py::test_prompt_and_confirm_ansi_respects_color[prompt-color]', 'tests/test_t...
- `click-command-aliases`: G4/G5: no implementation passed all feature tests without regressions; still failing ['test_command_and_decorator_aliases_init', 'test_group_get_command_resolution', 'test_group_invocation_with_alias', 'test_help_outp...
- `click-mutually-exclusive-options`: G4/G5: no implementation passed all feature tests without regressions; still failing ['test_mutually_exclusive_error', 'test_mutually_exclusive_multiple_options']
- `click-open-file-atomic-backup`: G4/G5: no implementation passed all feature tests without regressions; still failing ['test_open_file_atomic_backup_write_failure']
- `click-prompt-mask-char`: G7 mutation: kill rate 0.42 < 0.6
- `click-prompt-select-menu`: G4/G5: no implementation passed all feature tests without regressions; still failing ['test_prompt_select_abort_eof']

No two shipped tasks share both subsystem and change kind (6 distinct cells for 6 tasks); pairwise distances are in [variation.md](evidence/variation.md).

## Why a factory needs guards

A coding task is only useful for evaluating AI agents if it is **solvable** (the reference passes), **not already
solved** (the tests fail on the untouched repo), **regression-safe** (existing tests still pass), **sensitive**
(a wrong implementation fails), **fair** (the tests check only what the statement says, the lesson behind
SWE-bench Verified) and **new** (the feature is not already upstream, the contamination lesson behind LiveCodeBench).
Kaarkhana turns each of those properties into a gate that runs automatically, and a failed gate sends a written
critique back to the stage that owns it.

```
repo + commit
 P0 profile ......... build the Harbor environment image; run the suite 3x; pass_to_pass = tests passing every time
 P1 ideate .......... the model proposes features on a variation grid (subsystem x change kind x surface)
  G1 novelty ........ the new identifiers must not exist at base or on upstream main (contamination guard),
                      and the feature must be testable without time, threads, randomness or network
 P2 select .......... max-min diversity selection; near-duplicates rejected with a reason
 P3 statement ....... instruction.md with numbered requirements R1..Rn
  G2 statement ...... structured, complete, and leaks neither tests nor solution
 P4 tests ........... written from the statement ONLY; every test tagged `# covers: R?`
  G8 fairness ....... checklist judge: each test asserts only what its requirements state; every R is covered
  G3 fail at base ... every feature test fails on the untouched repo        (= Harbor nop 0.0)
 P5 implement ....... reference patch with a test-feedback loop
  G4 pass ........... every feature test passes with the patch
  G5 no regression .. every pass_to_pass test still passes
  G7 mutation ....... mutants of the reference patch must be caught; survivors go back to the test writer,
                      which may add tests that are kept only if they fail at base, pass with the patch and are fair
  G6 stability ...... G3-G5 repeated on the final tests; identical outcomes
 P6 package ......... Harbor task directory, LF-only, manifest.sha256
  G9 harbor ......... harbor run -a nop => 0.0 and -a oracle => 1.0
```

## Quick start

Requirements: Linux with Docker (Harbor needs it), Python 3.12+, `git`.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[validate,dev]"            # harbor==0.25.* and pytest
export KK_LLM_API_KEY=...                   # any OpenAI-compatible endpoint; default is the Gemini API
python -m kaarkhana run --repo click --run-id my-run
python -m kaarkhana validate --tasks tasks  # Harbor nop/oracle matrix for the shipped packages
```

Every run ends with `runs/<id>/report.html`: one self-contained page with the funnel, a gate matrix, each shipped
task (statement, tests, patch) and every rejected candidate with the gate and reason that stopped it.

Reproduce the sample run **offline, without any API key**, from its recorded model exchanges. `replay` copies the
cassette to a scratch folder, reruns the whole line (Docker is still used for every test gate) with the recorded
arguments and upstream commit, then compares each rebuilt package with the shipped one byte for byte:

```bash
python -m kaarkhana replay --run-id sample --out /tmp/kaarkhana-replay   # exit 0 = every package identical
python -m kaarkhana package --run-id sample --tasks tasks   # rebuild the shipped packages from runs/sample/drafts
```

## Repository layout

| Path | What |
|---|---|
| `kaarkhana/` | the factory (standard library only) |
| `kaarkhana/adapters/` | repo-specific knowledge: Dockerfile, test command, API outline (click implemented) |
| `kaarkhana/stages/` | P0-P6 and the gates |
| `kaarkhana/prompts/` | every prompt, as markdown |
| `kaarkhana/templates/` | the verifier shipped in every task: `test.sh`, `score.py`, `kk_results.py`, `solve.sh` |
| `tasks/` | the sample task packages (Harbor format) |
| `evidence/` | validation evidence: Harbor matrix, gate results, mutation results, variation report |
| `runs/sample/` | the sample run: recorded model exchanges, per-task histories, profiles |
| `tests/` | unit tests for the factory (gates, transport, selection, packaging) |
| `tools/` | developer helpers: sync to a Docker host, an ideation smoke check, a packaging smoke check |
| `TECHNICAL.md` | design decisions, assumptions, models, variation strategy, limitations |

## License

MIT for Kaarkhana. Generated tasks contain patches against click (BSD-3-Clause); see each `task.toml`.
