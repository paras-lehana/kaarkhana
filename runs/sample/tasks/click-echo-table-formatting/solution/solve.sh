#!/bin/bash
# Oracle solution: apply the reference source patch to the repository at the base commit.
set -euo pipefail
cd /repo
git apply --whitespace=nowarn /solution/solution.patch
