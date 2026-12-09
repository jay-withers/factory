#!/usr/bin/env bash
# SessionStart hook. Best effort: offline or slow, it says so and lets the session start.
# Whatever it prints goes into Claude's context, so it keeps to a summary.
set -uo pipefail

root="${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}"

if ! timeout 5 gh api user --silent >/dev/null 2>&1; then
  echo "repos/ not synced at session start: gh is offline or not logged in" \
    "(run \`make login\`). Clones may be stale."
  exit 0
fi

if out="$(timeout 120 "$root/scripts/sync.sh" 2>&1)"; then
  grep -E '^[!?+] |^Synced ' <<<"$out" | sed 's/^/repos\/ sync: /'
  [[ -x "$root/scripts/architecture-check.py" && -f "$root/docs/architecture.md" ]] &&
    "$root/scripts/architecture-check.py" 2>&1 | sed 's/^/deck check: /'
  # One count: `make standard-check` prints the list.
  [[ -x "$root/scripts/standard-check.py" ]] &&
    timeout 30 "$root/scripts/standard-check.py" --summary 2>&1 | sed 's/^/standard check: /'
else
  echo "repos/ sync at session start failed or timed out; clones may be stale." \
    "Last output:"
  tail -n 5 <<<"$out"
fi
exit 0
