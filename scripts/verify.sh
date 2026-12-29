#!/usr/bin/env bash
# Verify a worktree before it ships (lint, docs check, type check, tests, red check) and record the
# exact tree that passed: require-verified.py refuses a push of any other tree.
# Usage: ../../scripts/verify.sh from the worktree, or `make verify DIR=worktrees/<name>`.
set -euo pipefail

scripts="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dir="${1:-.}"
cd "$dir"
top="$(git rev-parse --show-toplevel)"
cd "$top"

# Not `make -n`, which still runs a recipe line naming $(MAKE): a failing test there read as
# "no target", so verify skipped the tests and passed.
has_target() { grep -qE "^$1:" <<<"$(make -pRrq : 2>/dev/null)"; }

# The sandbox blocks Unix sockets, which Terraform providers and tflint plugins need. A
# Terraform-only repo stops here; elsewhere those hooks are skipped and CI still runs them.
# pre-commit strips the sandbox's proxy login from GIT_CONFIG_PARAMETERS, so pass it the way
# pre-commit keeps.
if [[ -n "${SANDBOX_RUNTIME:-}" ]]; then
  # The sandbox keeps a factory worktree's .git read-only, and the record lives there.
  if [[ ! -w "$(git rev-parse --git-path .)" ]]; then
    echo "verify: this worktree's git directory is read-only in Claude Code's" >&2
    echo "Bash sandbox, so the result can't be recorded. Run verify outside it." >&2
    exit 1
  fi
  files="$(git ls-files)"
  if { grep -q '\.tf$' <<<"$files" \
    && ! grep -qE '(^|/)(Dockerfile|pyproject\.toml|package\.json|go\.mod)$' <<<"$files"; } \
    || { has_target test && grep -qw terraform <<<"$(make -n test 2>/dev/null)"; }; then
    echo "verify: this is a Terraform repo, and Terraform can't load providers in" >&2
    echo "Claude Code's Bash sandbox (it blocks Unix sockets). Run verify outside it." >&2
    exit 1
  fi
  sandbox_skip=terraform_validate,tflint,tflint-per-env,tflint-per-component
  export SKIP="${SKIP:+$SKIP,}$sandbox_skip"
  n="${GIT_CONFIG_COUNT:-0}"
  export "GIT_CONFIG_KEY_$n=http.proxyAuthMethod" "GIT_CONFIG_VALUE_$n=basic"
  export GIT_CONFIG_COUNT=$((n + 1))
  echo "==> sandboxed: skipping $sandbox_skip (CI runs them)"
fi

echo "==> lint ($top)"
# Both, when `make lint` does more than pre-commit: some repos' is something else entirely.
if [[ -f .pre-commit-config.yaml ]]; then
  pre-commit run --all-files
fi
if has_target lint && ! grep -q "pre-commit run" <<<"$(make -n lint 2>/dev/null)"; then
  make lint
fi

# References already broken on the base branch only warn. factory's docs mostly name other
# repos' files, so a factory worktree gets the links check only.
echo "==> docs"
kinds=()
if [[ "$(git rev-parse --path-format=absolute --git-common-dir)" \
  == "$(git -C "$scripts" rev-parse --path-format=absolute --git-common-dir)" ]]; then
  kinds=(--only links)
fi
if default="$(git symbolic-ref --quiet --short refs/remotes/origin/HEAD)" \
  && base="$(git merge-base HEAD "$default")"; then
  "$scripts/docs-check.py" "${kinds[@]}" --base "$base" .
else
  echo "    no origin/HEAD to compare with: checking links only"
  "$scripts/docs-check.py" --only links .
fi
if [[ ${#kinds[@]} -gt 0 && -f docs/architecture.md ]]; then
  catalog="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")/CATALOG.md"
  if [[ -f "$catalog" ]]; then
    scripts/architecture-check.py --catalog "$catalog"
  else
    echo "    no CATALOG.md to check docs/architecture.md against: run make sync"
  fi
fi

if has_target typecheck; then
  echo "==> typecheck"
  make typecheck
fi

if has_target test; then
  echo "==> test"
  make test
else
  echo "==> test: no 'make test' target here, skipped"
fi

echo "==> red check"
if [[ -n "${base:-}" ]]; then
  "$scripts/red-check.py" --base "$base" .
else
  echo "    no origin/HEAD to compare with: skipped"
fi

# A throwaway index, so the real one is left alone.
index="$(mktemp)"
trap 'rm -f "$index"' EXIT
cp "$(git rev-parse --git-path index)" "$index" 2>/dev/null || true
GIT_INDEX_FILE="$index" git add -A
tree="$(GIT_INDEX_FILE="$index" git write-tree)"

# Inside the worktree's .git dir, so it's never committed or shared.
printf '%s\n' "$tree" > "$(git rev-parse --git-path factory-verified)"
echo "==> verified tree $tree"
