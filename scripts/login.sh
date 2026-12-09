#!/usr/bin/env bash
# Make sure gh is logged in (`make login`). Safe in ~/.bashrc: quiet in non-interactive shells.
set -euo pipefail

[[ -t 0 && -t 1 ]] || exit 0

# `gh auth token` succeeds on a revoked token, so check against the API. Only a 401 prompts:
# an offline terminal must stay quiet.
if gh auth token >/dev/null 2>&1; then
  err="$(timeout 5 gh api user --silent 2>&1 >/dev/null)" && exit 0
  [[ "${err}" == *"HTTP 401"* || "${err}" == *"Bad credentials"* ]] || exit 0
  reason="GitHub CLI's token is no longer valid."
else
  reason="GitHub CLI is not logged in."
fi

root="$(cd "$(dirname "$0")/.." && pwd)"

echo "${reason} Logging in (Ctrl-C to skip until the next terminal)."
gh auth login --hostname github.com --git-protocol https --web
gh auth setup-git --hostname github.com
make -C "$root" sync
