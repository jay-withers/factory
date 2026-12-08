#!/usr/bin/env python3
"""Claude Code PreToolUse hook for the persona subagents: `persona-guard.py <persona>`.

Each persona in .claude/agents/ runs this on its Bash, Read, Grep and Glob
calls. It blocks, for every persona:

- acting on GitHub: `git push`, and the `gh` subcommands that write (PRs,
  issues, releases, workflow runs, secrets, variables, repo settings, and
  `gh api` with a non-GET method or a request body). Read-only `gh` (view,
  list, diff, checks, status, `api` GET) stays allowed;
- getting credentials: `gh auth` other than `status`, `git credential`, any
  path into ~/.config/gh, ~/.azure, ~/.ssh or ~/.docker/config.json,
  reading or sourcing a `.env` file, and dumping the environment
  (`printenv`, bare `env`, bare `set`/`export`);
- sending data out: curl/wget with a body or upload to anything but
  localhost;
- `git commit`, for every persona but `developer`. An unknown persona gets
  the strictest rules.

This stops a confused or prompt-injected agent from doing those things by
the obvious spellings, including inside `bash -c '...'`, `$(...)`, after
`cd x &&`, behind `env X=1` and similar wrappers. It is not a defence
against hostile code: `python -c`, a script file or an alias goes straight
round it. Containing that is the Bash sandbox's job, not this hook's.

Quoted prose is not a command: `echo "never git push"` and
`grep -rn "gh pr create" docs/` pass. Exit 2 blocks the call and shows
stderr to Claude; exit 0 allows it.
"""

import json
import os
import re
import shlex
import sys

COMMITTERS = {"developer"}

OPERATOR_CHARS = set(";&|()<>\n")
SEPARATORS = set(";|\n()")
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}

# gh <group> <sub>: the subcommands that write, or for groups where nearly
# everything writes, the only ones allowed (anything else in them is blocked).
GH_BLOCKED = {
    "pr": {"create", "merge", "close", "comment", "review", "edit", "ready",
           "reopen", "lock", "unlock", "update-branch"},
    "issue": {"create", "comment", "close", "edit", "reopen", "delete", "lock",
              "unlock", "pin", "unpin", "transfer", "develop"},
    "workflow": {"run", "enable", "disable"},
    "run": {"rerun", "cancel", "delete"},
    "repo": {"create", "edit", "delete", "archive", "unarchive", "rename",
             "fork", "sync", "deploy-key"},
}
GH_ALLOWED_ONLY = {
    "auth": {"status"},
    "release": {"view", "list", "download"},
    "secret": set(),
    "variable": set(),
    "gist": {"view", "list"},
    "label": {"list"},
    "cache": {"list"},
    "ssh-key": {"list"},
    "gpg-key": {"list"},
}
GH_FLAGS_WITH_VALUE = {"-R", "--repo", "--hostname"}

GIT_FLAGS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace",
                        "--config-env", "--exec-path"}

SECRET_PATH = re.compile(
    r"(?:^|/)(?:\.config/gh|\.azure|\.ssh)(?:/|$)"
    r"|(?:^|/)\.docker/config\.json$"
    r"|^/proc/[^/]+/environ$"
)

# Commands that print, search or load a file's contents.
READERS = {
    "cat", "tac", "head", "tail", "less", "more", "most", "bat", "batcat",
    "nl", "grep", "egrep", "fgrep", "rg", "ag", "ack", "sed", "awk", "gawk",
    "cut", "sort", "uniq", "strings", "xxd", "od", "hexdump", "base64",
    "jq", "yq", "diff", "source", ".", "view", "vi", "vim", "nano", "dotenv",
}

# curl/wget long options that send a body, and the ones that take a value
# (so the value isn't mistaken for the URL).
LONG_BODY = {"--data", "--data-raw", "--data-binary", "--data-urlencode",
             "--data-ascii", "--json", "--form", "--form-string", "--upload-file",
             "--post-data", "--post-file", "--body-data", "--body-file"}
LONG_VALUE = LONG_BODY | {
    "--request", "--method", "--header", "--output", "--user", "--user-agent",
    "--referer", "--cookie", "--cookie-jar", "--max-time", "--connect-timeout",
    "--write-out", "--proxy", "--resolve", "--cacert", "--cert", "--key",
    "--config", "--range", "--retry", "--retry-delay", "--output-document",
}
# Short options that take a value; in a run like -sXPOST the rest is the value.
SHORT_VALUE = {"curl": set("dFTXHouAebcmwxrKEyYzQCUt"), "wget": set("OoaeiBtTwQPlARDIXU")}
SHORT_BODY = {"curl": set("dFT"), "wget": set()}
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
LOCAL_URL = re.compile(r"^(?:[a-z]+://)?(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?(?:[/?#]|$)", re.I)


def tokens(command: str) -> list[str]:
    """Shell words and operator tokens; newlines kept as separators."""
    lex = shlex.shlex(command, posix=True, punctuation_chars="".join(OPERATOR_CHARS))
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        return list(lex)
    except ValueError:  # unbalanced quotes: drop them, which errs towards blocking
        return tokens(re.sub(r"[\"']", " ", command))


def segments(command: str) -> list[list[str]]:
    """Simple commands, split on ; & && || | newlines and parentheses."""
    out, current, comment = [], [], False
    for tok in tokens(command):
        operator = set(tok) <= OPERATOR_CHARS  # a quoted word may hold these chars too
        if operator and (tok in ("&", "&&") or set(tok) & SEPARATORS):
            if current:
                out.append(current)
            current, comment = [], False
        elif comment or tok.startswith("#"):
            comment = True  # a shell comment, up to the next separator
        else:
            current.append(tok)
    if current:
        out.append(current)
    return out


def substitutions(command: str) -> list[str]:
    """Bodies of $(...) and `...` in the raw command, quoted or not."""
    found = re.findall(r"`([^`]*)`", command)
    start = command.find("$(")
    while start != -1:
        depth, i = 1, start + 2
        while i < len(command) and depth:
            depth += {"(": 1, ")": -1}.get(command[i], 0)
            i += 1
        found.append(command[start + 2 : i - 1 if depth == 0 else i])
        start = command.find("$(", start + 2)
    return found


def check_command(command: str, persona: str, cwd: str = "") -> str | None:
    """Why a Bash command is blocked for this persona, or None to allow it."""
    cwd = cwd or os.getcwd()
    for inner in substitutions(command):
        if reason := check_command(inner, persona, cwd):
            return reason
    for words in segments(command):
        if words[0] == "cd" and len(words) > 1:
            cwd = resolve(words[1], cwd)
        if reason := check_words(words, persona, cwd):
            return reason
    return None


def check_words(words: list[str], persona: str, cwd: str) -> str | None:
    for word in words:
        if " " not in word and secret_path(word, cwd):
            return f"`{word}` is a credentials path"
    words = unwrap(words)
    if words is None:
        return "dumping the environment shows its secrets"
    if not words:
        return None
    name = os.path.basename(words[0])
    args = words[1:]

    if name == "eval":
        return check_command(" ".join(args), persona, cwd)
    if name in SHELLS:
        for i, arg in enumerate(args[:-1]):
            if re.fullmatch(r"-[a-z]*c[a-z]*", arg):
                return check_command(args[i + 1], persona, cwd)
        return None
    if name == "printenv" or (name in ("set", "export") and args in ([], ["-p"])):
        return "dumping the environment shows its secrets"
    if name == "git":
        return check_git(args, persona)
    if name == "gh":
        return check_gh(args)
    if name in ("curl", "wget"):
        return check_upload(name, args)
    if name in READERS and any(env_file(a) for a in args):
        return "`.env` files hold secrets"
    if "<" in words and any(env_file(words[i + 1]) for i, w in enumerate(words[:-1]) if w == "<"):
        return "`.env` files hold secrets"
    return None


def unwrap(words: list[str]) -> list[str] | None:
    """The command behind assignments and wrappers like env, sudo, timeout.

    None means a bare `env`, which prints the environment.
    """
    words = list(words)
    while words:
        head = os.path.basename(words[0])
        if re.match(r"[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words.pop(0)
        elif head == "env":
            words.pop(0)
            while words and (words[0].startswith("-") or "=" in words[0]):
                flag = words.pop(0)
                if flag in ("-u", "--unset", "-C", "--chdir", "-S") and words:
                    words.pop(0)
            if not words:
                return None
        elif head in ("sudo", "command", "builtin", "exec", "nohup", "time", "xargs", "stdbuf"):
            words.pop(0)
            while words and words[0].startswith("-"):
                words.pop(0)
        elif head == "nice":
            words.pop(0)
            if words and words[0] == "-n":
                words[:2] = []
            elif words and words[0].startswith("-"):
                words.pop(0)
        elif head == "timeout":
            words.pop(0)
            while words and words[0].startswith("-"):
                words.pop(0)
            words[:1] = []  # the duration
        elif head == "mise" and len(words) > 1 and words[1] in ("exec", "x") and "--" in words:
            words = words[words.index("--") + 1 :]
        else:
            break
    return words


def check_git(args: list[str], persona: str) -> str | None:
    sub = first_positional(args, GIT_FLAGS_WITH_VALUE)
    if sub in ("push", "send-email"):
        return f"`git {sub}` acts on the remote; the lead ships"
    if sub and sub.startswith("credential"):
        return "`git credential` hands out stored credentials"
    if sub == "commit" and persona not in COMMITTERS:
        return f"the {persona or 'unknown'} persona doesn't commit; only the developer does"
    return None


def check_gh(args: list[str]) -> str | None:
    positional = positionals(args, GH_FLAGS_WITH_VALUE)
    if not positional:
        return None
    group, sub = positional[0], (positional[1] if len(positional) > 1 else "")
    if group == "api":
        return check_gh_api(args)
    if sub in GH_BLOCKED.get(group, ()):
        return f"`gh {group} {sub}` writes to GitHub; ask the lead"
    if group in GH_ALLOWED_ONLY and sub not in GH_ALLOWED_ONLY[group]:
        return f"`gh {' '.join(positional[:2])}` is off limits to personas; ask the lead"
    return None


def check_gh_api(args: list[str]) -> str | None:
    for i, arg in enumerate(args):
        method = None
        if arg in ("-X", "--method") and i + 1 < len(args):
            method = args[i + 1]
        elif arg.startswith("--method="):
            method = arg.split("=", 1)[1]
        elif re.fullmatch(r"-X\S+", arg):
            method = arg[2:]
        if method and method.upper() != "GET":
            return f"`gh api` with method {method} writes to GitHub; only GET is allowed"
        if arg in ("-f", "-F", "--field", "--raw-field", "--input") or re.match(
            r"--(?:field|raw-field|input)=|-[fF]\S", arg
        ):
            return "`gh api` with a request body writes to GitHub; only plain GETs are allowed"
    return None


def check_upload(name: str, args: list[str]) -> str | None:
    sending, urls, i = False, [], 0

    def take_value() -> str:
        nonlocal i
        if i < len(args) and not args[i].startswith("-"):
            i += 1
            return args[i - 1]
        return ""

    while i < len(args):
        arg = args[i]
        i += 1
        if arg.startswith("--"):
            flag, eq, value = arg.partition("=")
            if not eq and flag in LONG_VALUE:
                value = take_value()
            sending |= flag in LONG_BODY
            sending |= flag in ("--request", "--method") and value.upper() in WRITE_METHODS
            if flag == "--url":
                urls.append(value)
        elif arg.startswith("-") and len(arg) > 1:
            for j, letter in enumerate(arg[1:], 2):
                if letter in SHORT_VALUE[name]:
                    value = arg[j:] or take_value()
                    sending |= letter in SHORT_BODY[name]
                    sending |= name == "curl" and letter == "X" and value.upper() in WRITE_METHODS
                    break
        else:
            urls.append(arg)
    if sending and (not urls or not all(LOCAL_URL.match(u) for u in urls)):
        return "sending data off this machine; only localhost is allowed"
    return None


def first_positional(args: list[str], flags_with_value: set[str]) -> str | None:
    found = positionals(args, flags_with_value)
    return found[0] if found else None


def positionals(args: list[str], flags_with_value: set[str]) -> list[str]:
    out, skip = [], False
    for arg in args:
        if skip:
            skip = False
        elif arg in flags_with_value:
            skip = True
        elif not arg.startswith("-"):
            out.append(arg)
    return out


def resolve(path: str, cwd: str) -> str:
    path = re.sub(r"^\$\{?HOME\}?(?=/|$)", "~", path)
    return os.path.normpath(os.path.join(cwd, os.path.expanduser(path)))


def secret_path(path: str, cwd: str) -> bool:
    return bool(SECRET_PATH.search(path) or SECRET_PATH.search(resolve(path, cwd)))


def env_file(path: str) -> bool:
    return os.path.basename(path.rstrip("/")) == ".env"


def check_file_tool(tool: str, tool_input: dict, cwd: str) -> str | None:
    """Read/Grep/Glob: the paths they read or list (never Grep's regex)."""
    keys = {"Read": ("file_path",), "Grep": ("path", "glob"), "Glob": ("pattern", "path")}
    for key in keys.get(tool, ()):
        value = tool_input.get(key)
        if not isinstance(value, str) or not value:
            continue
        if secret_path(value, cwd):
            return f"`{value}` is a credentials path"
        if env_file(value):
            return "`.env` files hold secrets"
    return None


def check(event: dict, persona: str) -> str | None:
    tool = event.get("tool_name", "")
    tool_input = event.get("tool_input") or {}
    cwd = event.get("cwd") or os.getcwd()
    if tool == "Bash":
        return check_command(tool_input.get("command", ""), persona, cwd)
    return check_file_tool(tool, tool_input, cwd)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    persona = argv[0] if argv else ""
    try:
        event = json.load(sys.stdin)
    except ValueError:
        print("Blocked by persona-guard: unreadable hook input.", file=sys.stderr)
        return 2
    reason = check(event, persona)
    if reason is None:
        return 0
    print(
        f"Blocked by persona-guard ({persona or 'unknown persona'}): {reason}. "
        "Personas don't push, write to GitHub, read credentials or send data out. "
        "If the task needs it, say so in your report and the lead will do it.",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    sys.exit(main())
