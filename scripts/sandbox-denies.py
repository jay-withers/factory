#!/usr/bin/env python3
"""Keep the Bash sandbox's denyWrite list covering every clone's git hooks.

    scripts/sandbox-denies.py [ROOT]

ROOT is the factory checkout (default: the one this script lives in). When
ROOT/.claude/settings.local.json turns on Claude Code's Bash sandbox (it has a
top-level `sandbox` object), this sets `sandbox.filesystem.denyWrite` to the
hand-added entries already there, in their order, followed by
`ROOT/repos/<name>/.git/hooks` and `ROOT/repos/<name>/.git/config` for every
clone, sorted by name. That stops sandboxed code planting a hook (or setting
core.hooksPath) that a later unsandboxed `git commit` in the clone would run.
The paths are literal because on Linux the sandbox silently ignores a
mid-path `*` glob. Entries for clones that have gone are dropped.

Without the file or its `sandbox` object this does nothing: machines without
the sandbox stay untouched. scripts/sync.sh runs it after every sync. It
always exits 0, warning on stderr when the file isn't valid JSON, so a broken
settings file never fails a sync.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]


def generated(root: str) -> re.Pattern[str]:
    return re.compile(re.escape(f"{root}/repos/") + r"[^/]+/\.git/(hooks|config)")


def clone_entries(root: str) -> list[str]:
    repos = Path(root) / "repos"
    if not repos.is_dir():
        return []
    names = sorted(p.name for p in repos.iterdir() if (p / ".git").is_dir())
    return [f"{root}/repos/{n}/.git/{leaf}" for n in names for leaf in ("hooks", "config")]


def update(root: str) -> str | None:
    """Rewrite the settings file if needed; return the message to print."""
    path = Path(root) / ".claude" / "settings.local.json"
    try:
        text = path.read_text()
    except FileNotFoundError:
        return None
    try:
        settings = json.loads(text)
    except json.JSONDecodeError as e:
        print(f"! sandbox: {path} is not valid JSON ({e}) - left alone", file=sys.stderr)
        return None
    sandbox = settings.get("sandbox") if isinstance(settings, dict) else None
    if not isinstance(sandbox, dict):
        return None

    filesystem = sandbox.setdefault("filesystem", {})
    deny = filesystem.get("denyWrite", []) if isinstance(filesystem, dict) else None
    if not isinstance(deny, list):
        print(f"! sandbox: {path} has a malformed sandbox.filesystem - left alone", file=sys.stderr)
        return None
    pattern = generated(root)
    kept = [e for e in deny if not (isinstance(e, str) and pattern.fullmatch(e))]
    clones = clone_entries(root)
    filesystem["denyWrite"] = kept + clones

    new_text = json.dumps(settings, indent=2) + "\n"
    if new_text == text:
        return None
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".settings.local.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(new_text)
        os.chmod(tmp, path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
    return f"sandbox: denyWrite now covers {len(clones) // 2} clones"


def main(argv: list[str]) -> int:
    root = os.path.abspath(argv[0]) if argv else str(DEFAULT_ROOT)
    if message := update(root):
        print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
