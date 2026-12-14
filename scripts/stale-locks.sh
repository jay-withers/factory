#!/usr/bin/env bash
# Delete leftover .git/config.lock files in ROOT and its clones: empty, read-only and over an
# hour old. Claude Code's Bash sandbox can leave one behind; a real git lock is writable.
set -euo pipefail

root="${1:-$(cd "$(dirname "$0")/.." && pwd)}"

for lock in "$root"/.git/config.lock "$root"/repos/*/.git/config.lock; do
  [[ -f "$lock" ]] || continue
  if [[ -n "$(find "$lock" -maxdepth 0 -empty ! -perm /222 -mmin +60)" ]]; then
    rm -f "$lock" && echo "+ removed stale ${lock#"$root"/}"
  fi
done
