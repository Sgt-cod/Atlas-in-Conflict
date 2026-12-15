#!/usr/bin/env bash
# Keeps small JSON state on an orphan `state` branch so `main` never accumulates run data.
#   scripts/state_sync.sh pull   → clone (or init) ./state
#   scripts/state_sync.sh push   → commit + push ./state (3 retries)
set -euo pipefail
MODE="${1:?pull|push}"; DIR="${STATE_DIR:-state}"
: "${GITHUB_TOKEN:?GITHUB_TOKEN missing}"; : "${GITHUB_REPOSITORY:?GITHUB_REPOSITORY missing}"
URL="https://x-access-token:${GITHUB_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
case "$MODE" in
  pull)
    rm -rf "$DIR"
    if git ls-remote --exit-code --heads "$URL" state >/dev/null 2>&1; then
      git clone --quiet --depth 1 --branch state "$URL" "$DIR"
    else
      mkdir -p "$DIR"; git -C "$DIR" init -q -b state; git -C "$DIR" remote add origin "$URL"
      echo "state branch did not exist — initialised empty state"
    fi ;;
  push)
    cd "$DIR"
    git config user.name "worldbrief-bot"; git config user.email "actions@users.noreply.github.com"
    git remote set-url origin "$URL" 2>/dev/null || git remote add origin "$URL"
    git add -A
    git diff --cached --quiet && { echo "no state changes"; exit 0; }
    git commit -q -m "state: $(date -u +%FT%TZ) run ${GITHUB_RUN_ID:-local}"
    for i in 1 2 3; do
      git push --quiet origin HEAD:state && exit 0
      git pull --quiet --rebase origin state || true; sleep 3
    done
    echo "state push failed" >&2; exit 1 ;;
esac
