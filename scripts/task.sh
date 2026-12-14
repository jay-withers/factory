#!/usr/bin/env bash
# Create worktrees/<repo>--<branch> from the freshly fetched default branch and print its path.
set -euo pipefail

if [[ $# -ne 2 ]]; then
  echo "usage: $0 <repo> <branch>" >&2
  exit 2
fi
repo="$1"
branch="$2"

root="$(cd "$(dirname "$0")/.." && pwd)"
dir="$root/repos/$repo"
# factory has no clone under repos/: its worktrees come from this checkout.
[[ "$repo" == factory ]] && dir="$root"
worktree="$root/worktrees/$repo--${branch//\//-}"

if ! git -C "$dir" rev-parse --git-dir >/dev/null 2>&1; then
  echo "repos/$repo doesn't exist - check the name in CATALOG.md, or run 'make sync'" >&2
  exit 1
fi
if [[ -e "$worktree" ]]; then
  echo "$worktree already exists - carry on in it, or remove it first" >&2
  exit 1
fi

git -C "$dir" fetch --quiet --prune origin
default="$(git -C "$dir" symbolic-ref --short refs/remotes/origin/HEAD)"
default="${default#origin/}"

mkdir -p "$root/worktrees"
# --no-track: push to a same-named branch, not the default it was cut from, and write no git
# config, which a stale config.lock would fail.
git -C "$dir" worktree add --quiet --no-track -b "$branch" "$worktree" "origin/$default"

echo "$worktree"
