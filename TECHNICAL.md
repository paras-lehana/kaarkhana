# Kaarkhana: technical explanation

This document covers the design decisions, core assumptions, reused components, model choices, task-variation
strategy, validation evidence and known limitations. Every number here comes from a recorded run in `runs/`.

## 1. Problem framing

The brief asks for a **factory**, not a set of hand-written tasks: a pipeline that reads a repository at a real
commit and keeps producing feature-development tasks in Harbor format. The explainer session made three things
explicit: the pipeline must be reusable across repositories, **meaningful variation** is the hard part, and the
originality lies in the **guards and checkpoints** inside the pipeline.

We read that as one design goal: **every property that makes a task trustworthy is checked by code before the task
ships, and the check's output ships with the task.** A judge should never have to take a task on faith.

| Property a good task needs | Where it comes from | Gate |
|---|---|---|
| New, not already upstream; testable without timing or randomness | LiveCodeBench / SWE-bench Verified contamination lesson | G1 novelty + determinism screen |
| Clear, decided statement that gives nothing away | The statement is all the solver sees | G2 statement |
| Tests fail before the feature exists | Harbor `nop` must score 0.0 | G3 fail at base |
| Reference solution passes | Harbor `oracle` must score 1.0 | G4 pass with patch |
| Nothing else breaks | pass_to_pass regression rule | G5 no regression |
| Same result every time | Repeatability is 25% of the score | G6 stability |
| Tests catch wrong implementations | Mutation testing (recommended in the brief) | G7 mutation |
| Tests check only what is stated | SWE-bench Verified removed unfair tests | G8 fairness |
| Works in Harbor itself | The judges' own validation matrix | G9 Harbor nop/oracle |

## 2. Architecture

```
kaarkhana/
  cli.py            run | validate | profile
  factory.py        the line for one task: P3 -> P4 -> P5 and gates G2-G8, with bounded critique loops
  llm.py            OpenAI-compatible client, model failover, rate pacing, record/replay cassette
  repo.py           host-side git mirror: files at the base commit, novelty search on upstream main
  workbench.py      a container from the task's own environment image; runs tests, applies patches
  adapters/         repo-specific knowledge (Dockerfile, test command, API outline, test conventions)
  stages/           profile, ideate (+G1), select, author (statement +G2, tests, fairness G8), implement,
                    mutate (G7), package (P6), harbor (G9)
  prompts/          every prompt as markdown
  templates/        the verifier shipped inside every task (test.sh, score.py, kk_results.py, solve.sh)
```

**Why a workbench container.** Every factory check (G3-G7) runs in a long-lived container built from exactly the
`environment/Dockerfile` that ships in the task, with networking disabled. A test that passes in the factory passes
in Harbor for the same reason: it is the same image. Harbor is still run at the end (G9) as the authoritative check.

**Why critique loops instead of retries.** A failed gate returns a written critique to the stage that owns it,
and the stage retries once or twice with that critique; every version is kept in the task's history. The pattern
comes from our image pipeline (generate, look, approve or reject with a reason, retry with one targeted change).
Examples: a test that passes at base comes back as "this test exercises nothing new"; a surviving mutant comes back
as "changing `>=` to `>` in types.py was not detected by any test"; an unfair test comes back with the judge's
reason.

**Adjudication.** If an implementation written from the statement keeps failing a test, the factory does not
blindly trust either side. It sends the failing tests back to the test writer with the instruction to re-read the
statement and fix or drop a test only if it asserts something unspecified, then implements again, starting from the
earlier patch. Tasks that still disagree are rejected, never shipped.

**What the implementer sees.** Rounds 1-2 see the statement, the editable source files and the pytest failure output.
From round 3 they also see the source of the still-failing tests, as a developer would. The tests' fairness does not
depend on this: it is judged separately by G8 against the statement alone. The edits arrive as search/replace blocks;
what is judged is the container's files after each round, not whether every block applied.

**Mutation augmentation (G7).** Mutants are one-line changes to the lines the reference patch adds (flip a
comparison or a boolean, negate a condition, change a constant or an operator, return `None`, drop a `raise`, delete
a statement). The patched file is tokenised and only its code rows are mutated: docstrings and comments are never
touched, since no test could catch them, and bare annotations are never deleted, since that changes nothing at run
time. A patch with no valid mutant fails G7: its tests' sensitivity cannot be measured. A mutant that makes the feature tests hang is cut off after 90 s and counts as caught. If fewer than 60% of
the mutants are caught, the surviving ones go to the test writer, which may add 1-4 tests,
only for behaviour the statement specifies. An added test is kept only if it fails at base, passes with the patch and
the whole file still passes G8; existing tests are never rewritten.

## 3. The verifier inside every task

`tests/test.sh` (from `kaarkhana/templates/`):
1. writes 0 to the reward on any crash (an EXIT trap), so a broken run never yields a null reward;
2. restores `tests/` and `pyproject.toml` to the base commit and deletes files a solver may have planted
   (`conftest.py`, `pytest.ini`, `sitecustomize.py`, stale results), so editing tests cannot raise the score;
3. copies the hidden feature tests in and runs the **whole** suite once with a small pytest plugin
   (`kk_results.py`) that records one outcome per test id;
4. `score.py` applies the Innodata rule: any pass_to_pass test not passing gives 0.0; otherwise the reward is the
   share of fail_to_pass tests that pass.

Proven on the Docker host with probe tasks: a correct patch scores 1.0, a half-correct patch 0.5, a patch that
breaks one existing test 0.0, and the untouched repo 0.0.

Harbor-specific decisions (from reading the Harbor 0.25.0 source): `solution/solve.sh` applies
`solution/solution.patch` (Harbor never applies patches itself); the verifier runs in the shared container (the
`harbor task init` default "separate" mode would score the oracle 0); every file is written with LF endings (a CRLF
patch fails `git apply`); `base_commit` is written at the top level of `task.toml`, as the brief asks, and again
under `[metadata]`, which Harbor preserves.

## 4. Variation strategy

Variation is planned, not hoped for. Each candidate sits on a three-axis grid:

- **subsystem**: types, options, arguments, commands, context, help, termui, testing, completion, utils
- **change kind**: new param type, validation rule, new attribute, new API, output format, cross-parameter
  interaction, error behaviour
- **surface**: command-line parsing, help text, interactive prompt, Python API, test harness, environment

The ideation prompt asks for candidates in different cells and forbids sharing both subsystem and change kind. The
selector (`stages/select.py`) then picks by max-min distance (axis overlap 50%, text cosine 30%, touched-file
Jaccard 20%) and refuses any pair that shares two axes, has text cosine above 0.5, or touches mostly the same files
in the same subsystem. The judges' own counter-example (a "Black Friday" banner vs a "Christmas" banner) is a unit
test: the second is rejected with its reason. Each run writes `variation.md` with the grid, the pairwise distances and
every rejected candidate.

## 5. Repeatability

- **Record/replay cassette.** Every model exchange is stored under `runs/<id>/cassette/<sha256>.json`, keyed by the
  full request. `python -m kaarkhana replay --run-id sample` reruns the whole pipeline offline, with no key, into a
  scratch folder. Replay is **exact only**: a miss means the pipeline asked something different, so it fails loudly
  instead of calling a model or serving a look-alike answer.
- **Deterministic prompts.** Test-runner output that is quoted back to the implementer (pytest durations, object
  addresses, temp-dir counters) is masked inside the workbench, before any stage cuts or quotes it, and every command
  runs with `PYTHONHASHSEED=0` (pytest prints a dict comparison's differing items in hash order), so a prompt is a
  pure function of the code and the tests. A record run may reuse an earlier answer to an equivalent request, and it
  then stores that answer under the new request's own key, so its replay needs no guessing.
- **Byte-identical packages.** Each task has `manifest.sha256`. A package holds no timings (neither in gate records
  nor in history events), so it is a pure function of its content; `replay` ends by comparing every rebuilt manifest
  with the shipped one, and `package` rebuilds a run's shipped packages from its draft records without a model.
- **Pinned upstream.** G1 searches the upstream commit recorded in the run (`--upstream`), so a later replay sees the
  same "already upstream" answers.
- **Pinned environment.** `python:3.12-slim`, `pytest==9.0.2` (click's own lock file), depth-1 fetch of the exact
  base commit, the remote removed so a solver sees no future history.
- **Deterministic selection and mutation.** Both are pure functions with fixed tie-breaks.

## 6. Models and tools (declared, as the rules require)

| Role | Model / tool | Why |
|---|---|---|
| Ideation, statement, tests, implementation | `gemini-4-hydrogen`, then `gemini-3.6-flash`, then `gemini-3-flash-preview`, via the Gemini API's OpenAI-compatible endpoint; failover `gemini-3.5-flash-lite`, then `gemini-3.1-flash-lite` | The strongest models the free tier serves (the pro models have no free quota); zero cost |
| Fairness judge (G8) | `gemini-3.5-flash-lite`, then `gemini-3.1-flash-lite` | A per-item checklist; these models have 500 requests a day each, which keeps the strong models' small quota for writing |
| Validation | Harbor 0.25.0, Docker | The judges' own harness |
| Building Kaarkhana itself | Claude Code (Claude Opus 5.5) | Coding assistant for the pipeline source; it does not generate the sample tasks |

In the sample run the strong models' free daily quotas ran out early (the preview model allows 20 requests a
day), so most writing fell through to the failover: of 104 writing calls, `gemini-3.5-flash-lite` answered 82,
`gemini-4-hydrogen` 13 and `gemini-3.6-flash` 9 (`runs/sample/llm_calls.json`). The gates are why that is safe: a
weaker writer produces more rejections, not worse shipped tasks.

Any OpenAI-compatible endpoint can be swapped in with `KK_LLM_BASE_URL`, `KK_LLM_API_KEY`, `KK_LLM_MODELS` and
`KK_LLM_LIGHT_MODELS`. The model that answered each call is recorded in `runs/<id>/llm_calls.json` and in the cassette,
so the evidence page shows exactly which model wrote what.

Transport rules, all in `llm.py`: calls are spaced per model to stay under the free tier's requests per minute; a
429 body is read to tell a per-minute limit (wait for the time the server asks, then retry the same model) from a spent
daily quota (move to the next model at once); an overload 503 also moves the call on. Reasoning effort is set per
role (`medium` for ideation and implementation, `low` elsewhere), because a thinking model counts its hidden
reasoning against `max_tokens`: one statement was cut in half after about 15k reasoning tokens.

The fairness judge is a **checklist** judge (a verdict per test and per requirement), not a 0-100 score: in our
earlier experiments a single numeric LLM score could not separate good repositories from weak ones, while per-item
verdicts are checkable and give a usable critique.

## 6b. What the development runs taught the factory

Every guard below exists because a development run on click produced a bad task without it. Each fix has a unit test.

| Run | What went wrong | Guard added |
|---|---|---|
| dev1 | Statements carry their own code examples; the block extractor stopped at the first inner fence and cut the statement | markdown blocks run to the last bare fence |
| dev1 | G1 rejected features because a new keyword appeared as an English word inside an error message | novelty search counts Python identifier tokens only, not strings or comments |
| dev2 | A docstring line was mutated; no test can ever catch that, so the kill rate was understated | tokenise the patched file; never mutate lines without code |
| dev2 | Strengthening tests after G7 rewrote the whole file and lost good tests | augmentation adds tests only, each one verified (fails at base, passes with patch, fair) |
| dev3 | The prompt renderer re-scanned inserted source; click's f-strings contain `{{...}}` | single-pass template rendering |
| dev3 | A statement "thought aloud" inside a requirement ("wait, what should happen? Let's specify ...") and still passed | G2 rejects undecided requirements: questions, second thoughts, "returns X or raises Y" |
| dev3 | A feature about stdin timeouts cannot be tested deterministically | G1 determinism screen (time, threads, randomness, network) |
| s1 | The stronger model numbers requirements `1. R1:` or `1. **Label**:` | requirement ids normalised in code |
| s1 | A judge reply was a bare JSON list and only its first element was parsed | JSON extraction takes the outermost bracket |
| sample, 1st try | The strong model's free tier turned out to be 20 requests a day; four parallel workers spent it in two minutes and the run carried on with a weaker model | 429 bodies are read (per-minute vs per-day); the judge runs on high-quota models so the strong ones write; the run was stopped and redone |
| sample, 2nd try | After a model's daily-quota 429, a request already in flight succeeded and reset its strike count, so every worker slept out the model's 24-hour cool-down (found with a stack dump of the live process) | a cool-down longer than two minutes is never slept through: the model is skipped; the rerun reused the recorded answers |
| sample, wave 1 | Only 3 of 9 built tasks passed, and 5 unbuilt ideas were blocked as near-duplicates of selected tasks that were later rejected | selection waves: variation is enforced among the tasks that ship, so a later wave may build an idea that only clashed with a rejected task |
| sample, wave 1 | Four rejected tasks already passed every feature test in their last round; each was rejected because one more edit block in the same reply did not match the file (49 of 126 blocks recorded so far quoted a line the file does not have) | the container's files are judged, not the edit log: once the feature tests pass, the full suite runs (G5) even if a block did not apply, since the shipped patch is the files' diff |
| sample, wave 1 | A mutant of the mask-character feature looped forever inside a prompt; the mutation run waited out the 15-minute limit and the timeout exception crashed the task (and a timed-out `docker exec` leaves pytest running in the container) | every command runs under `timeout` inside the container; a feature-test file gets 90 s; a run that times out has no outcomes, so a hanging mutant counts as killed, the usual mutation-testing rule |
| sample, G7 audit | Checking the shipped tasks' evidence before submitting, one task had passed G7 with **zero** mutants. Its patch was calls and assignments only (no operator applied), and its main hunk began inside one docstring and ended inside the next, so the hunk-only guess of "inside a string" was inverted: the docstring prose looked like code and the whole new method looked like a string | the patched file is tokenised and its code rows decide what is mutated; a statement-deletion operator (`stmt` → `pass`) covers call-and-assignment code; zero valid mutants now fails G7 instead of passing it |
| sample, replay check | The first offline replay matched the run's verdict on 7 tasks, then rejected a task the run had shipped. A failing pytest log was quoted as its last 3,500 characters, cut **before** the timings were masked, so a different run time shifted the cut; the replay's look-alike lookup then served an older recorded answer that the run itself never used | output is masked before anything cuts it; a record run stores every answer it served under the request's exact key; replay is exact-only and fails loudly on a miss; the sample was regenerated and replayed again |
| sample, strict replay | The strict replay (no key) reached every verdict of the run and shipped the same 6 tasks, but the byte check failed on all 6. Each package differed in one line: the factory's final history event carried its wall-clock seconds (64.8 s in the run, 79.1 s in the replay) into `evidence.json`; instructions, tests, patches and Dockerfiles were identical | history events drop `seconds`, like gate records already did (test added); `kaarkhana package` rebuilt the shipped packages from the run's draft records (only that line changed); Harbor re-checked them 6/6 |
| sample, replay 2 | The second replay rebuilt 5 of 6 packages byte for byte. The sixth task hit a replay miss in its last implementation round: the recorded and the replayed prompt differed only in the order of two lines of a pytest assertion diff. pytest lists a dict comparison's differing items in hash order, and Python randomises string hashing in every process | every workbench command runs with `PYTHONHASHSEED=0` (test added); record mode's look-alike lookup ignores pytest's `E` detail lines and prefers the newest recording; the sample was rerun in record mode from the same cassette (all 13 verdicts and the same 6 packages, every one of the 126 answers from the recording, no model call) and replayed again with no key: 13 of 13 verdicts and **6/6 packages byte-identical**, no miss (`evidence/replay.log`) |

## 7. Assumptions

- A task is a new feature or a deliberate behaviour change, never a bug fix, and starts from an untouched release
  commit at which the whole suite passes (2,434 passing tests at click 8.5.1 with `less` installed for the pager
  tests).
- Feature tests live in one new file per task; existing test files are never modified, so pass_to_pass stays the
  repository's own suite.
- Tests use only public behaviour from the statement; new names are accessed inside each test so that every test
  fails individually (not at import) before the feature exists.
- Click's `stress` marker stays deselected, exactly as the repository's own configuration does.

## 8. Limitations (honest statement)

- Only the click adapter is implemented. The adapter interface (`adapters/base.py`) is what zod (vitest) and
  jsoncpp (ctest) would implement; they are roadmap, not built.
- The novelty gate searches identifiers, so it cannot prove that a pure behaviour change is new; G3 (tests must
  fail at base) is the second line of defence. It is deliberately conservative: a new keyword whose name already
  appears as any identifier in the source (`replace`, `style`) is rejected, so some genuinely new ideas are lost.
- The determinism screen is a word list; it can reject a deterministic feature that mentions time in its acceptance
  rules.
- The fairness judge is itself a model; its verdicts are evidence, not proof. Its full reasoning is kept per task.
- Mutation testing mutates only the lines the reference patch adds; it measures test sensitivity to the feature,
  not to the rest of the codebase.
- We did not run frontier coding agents against the tasks at scale to calibrate difficulty.

## 9. Validation evidence and manual fixes

| What | Where |
|---|---|
| Harbor 0.25 matrix: `nop` and `oracle` reward per shipped task (G9) | `evidence/harbor-matrix.md`, `.json`; trial results in `runs/sample/jobs/` |
| One page per run: funnel, gate matrix, shipped tasks, every rejection with its gate and reason | `evidence/report.html` |
| Every gate's inputs and verdict for a task, including each mutant and whether a test caught it | `tasks/<task>/evidence.json` |
| Full history of every task built, shipped or rejected (critiques, retries, implementation rounds) | `runs/sample/drafts/*.json` |
| The console log of the run | `runs/sample.log` |
| Every model call: stage, model that answered, tokens | `runs/sample/llm_calls.json` |
| Recorded model exchanges for an offline replay | `runs/sample/cassette/` |
| The strict offline replay of the sample (no key): every verdict and the byte comparison | `evidence/replay.log` |
| Base-commit profile (3 runs of the suite) and the pass_to_pass list | `evidence/profile.json`, `runs/sample/pass_to_pass.json` |
| Variation grid, pairwise distances and rejected near-duplicates | `evidence/variation.md` |

**Manual fixes: none.** No generated task file was edited by hand. Every problem found during development was fixed
in the pipeline (section 6b, each with a unit test) and the tasks were regenerated by a fresh run. After the last fix
(timings out of history events) the shipped packages were rebuilt by `python -m kaarkhana package` from the run's
own draft records, not by hand; the only change was that line of `evidence.json` and the manifest that hashes it.
