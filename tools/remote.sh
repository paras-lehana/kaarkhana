#!/usr/bin/env bash
# Sync this working tree to a Linux Docker host and optionally run a command there.
# Set KK_HOST (an ssh host name) and KK_REMOTE_DIR, or put them in tools/.remote (git-ignored).
#   tools/remote.sh                   # sync only
#   tools/remote.sh 'python -m pytest -q'   # sync, then run in $KK_REMOTE_DIR
#   tools/remote.sh --pull tasks evidence runs/sample   # copy generated folders back here
# Generated folders (tasks/, evidence/, runs/) are never pushed up, so a sync cannot overwrite rig output.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[ -f "$ROOT/tools/.remote" ] && . "$ROOT/tools/.remote"
HOST="${KK_HOST:?set KK_HOST to the ssh name of your Docker host}"
REMOTE="${KK_REMOTE_DIR:-kaarkhana}"
cd "$ROOT"

if [ "${1:-}" = "--pull" ]; then
  shift
  for d in "$@"; do
    mkdir -p "$d"
    ssh -o BatchMode=yes "$HOST" "cd $REMOTE && tar -czf - $d" | tar -xzf - -C "$ROOT"
    echo "pulled $d"
  done
  exit 0
fi

tar --exclude=./docs --exclude=./.git --exclude=./tasks --exclude=./evidence --exclude=./runs \
    --exclude=./.venv --exclude=__pycache__ --exclude=./.env -czf - . \
  | ssh -o BatchMode=yes "$HOST" "mkdir -p $REMOTE && tar -xzf - -C $REMOTE"

if [ $# -gt 0 ]; then
  ssh -o BatchMode=yes "$HOST" "cd $REMOTE && $*"
fi
