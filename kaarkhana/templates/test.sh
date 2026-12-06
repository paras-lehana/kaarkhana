#!/bin/bash
# Kaarkhana verifier, rendered by kaarkhana/stages/package.py from a string.Template.
# Restores the test files to the base commit, adds the feature tests, runs the suite and scores it.
# Harbor ignores this script's exit code: only /logs/verifier/reward.txt counts, so every exit path leaves a number.

LOG_DIR=/logs/verifier
REWARD="$$LOG_DIR/reward.txt"
KK_TEST_FILE="${TEST_FILE}"

mkdir -p "$$LOG_DIR"
write_zero_if_missing() {
  if [ ! -s "$$REWARD" ]; then echo 0 > "$$REWARD"; fi
}
trap write_zero_if_missing EXIT

give_up() {
  echo "kaarkhana verifier: $$1; reward 0" >&2
  echo 0 > "$$REWARD"
  exit 0
}

# Never score a results file the agent could have planted.
rm -f "$$LOG_DIR/results.json" "$$LOG_DIR/report.json" "$$LOG_DIR/pytest.txt"

cd /repo || give_up "no /repo"

# Put every test and config path back to the base commit; drop test files the agent added (tracked or not).
git checkout -q --no-overlay ${BASE_COMMIT} -- ${RESTORE_PATHS} || give_up "could not restore ${RESTORE_PATHS}"
git clean -qfdx -- tests || give_up "could not clean tests"
# Untracked root files that pytest or Python would load ahead of ours (config, conftest, plugin shadowing).
git clean -qfx -- conftest.py pytest.ini tox.ini setup.cfg kk_results.py sitecustomize.py usercustomize.py \
  || give_up "could not clean root config files"

mkdir -p "$$(dirname "$$KK_TEST_FILE")"
cp "/tests/feature/$${KK_TEST_FILE##*/}" "$$KK_TEST_FILE" || give_up "could not install the feature tests"

{ ${TEST_COMMAND}; } > "$$LOG_DIR/pytest.txt" 2>&1
echo "pytest exit code: $$?"
tail -n 5 "$$LOG_DIR/pytest.txt"

python3 /tests/score.py \
  --results "$$LOG_DIR/results.json" \
  --f2p /tests/fail_to_pass.json \
  --p2p /tests/pass_to_pass.json \
  --reward "$$REWARD" \
  --report "$$LOG_DIR/report.json"
echo "reward: $$(cat "$$REWARD" 2>/dev/null)"
