#!/usr/bin/env python3
"""Claude Code PreToolUse hook for the persona subagents: `persona-guard.py <persona>`.

Each persona in .claude/agents/ runs this on its Bash, Read, Grep and Glob
calls. It blocks, for every persona:

- acting on GitHub: `git push`, and any `gh` that isn't on the read-only
  list (view, list, diff, checks, status, search, `secret`/`variable list`,
  `api` GET with no body). Anything unknown is blocked;
- getting credentials: `gh auth` other than `status` (and never with
  `--show-token`), `git credential`, any path or glob into a credential
  store (gh, gcloud, Azure, SSH, kube, Docker, Claude, git-credentials,
  netrc, Terraform), a recursive search from a directory above one, reading
  or sourcing a `.env` or `.env.*` other than `.env.example`,
  `docker compose config`, and dumping the environment (`printenv`, bare
  `env`, bare `set`/`export`);
- sending data out: curl/wget to anything but localhost with a body, an
  upload, or a `$var`/`$(...)` in its arguments;
- for every persona but `developer`: `git commit` and the other commands
  that change history (merge, rebase, reset, tag, stash, ...). An unknown
  persona gets the strictest rules.

This stops a confused or prompt-injected agent from doing those things by
the obvious spellings, including inside `bash -c '...'`, `$(...)`, after
`cd x &&`, behind `env X=1`, `sudo` and similar wrappers. It is not a
defence against hostile code: `python -c`, a script file or a git alias
goes straight round it. Containing that is the Bash sandbox's job.

Known gaps short of that:
- the hook fails open if it can't run at all: a missing script or a broken
  `python3` exits non-2, which Claude Code treats as "allow". Inside the
  hook every error blocks;
- `grep -r` across a project can still cross a `.env` (rg skips gitignored
  files, grep doesn't);
- `gh api graphql` is blocked even for queries, since they need `-f`.

Quoted prose is not a command: `echo "never git push"` and
`grep -rn "gh pr create" docs/` pass, and heredoc bodies are data. Exit 2
blocks the call and shows stderr to Claude; exit 0 allows it.
"""

import json
import os
import fnmatch
import re
import sys

COMMITTERS = {"developer"}

SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
# Commands that run the rest of their arguments as a command, with their
# options that take a separate value.
WRAPPERS = {
    "env": {"-u", "--unset", "-C", "--chdir", "-S", "--split-string"},
    "sudo": {"-u", "--user", "-g", "--group", "-h", "--host", "-p", "--prompt",
             "-C", "--close-from", "-D", "--chdir", "-r", "--role", "-t", "--type",
             "-U", "--other-user", "-T", "--command-timeout"},
    "xargs": {"-I", "-n", "--max-args", "-L", "--max-lines", "-P", "--max-procs",
              "-d", "--delimiter", "-E", "-s", "--max-chars", "-a", "--arg-file"},
    "timeout": {"-s", "--signal", "-k", "--kill-after"},
    "nice": {"-n", "--adjustment"},
    "stdbuf": {"-i", "--input", "-o", "--output", "-e", "--error"},
    "command": set(), "builtin": set(), "exec": {"-a"}, "nohup": set(), "time": set(),
}
REDIRECTS = {"<", ">", ">>", "<>", ">&", "<&", ">|", "&>", "&>>", "<<<"}
# Shell words that can come before a command in the same simple command.
KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{", "}", "fi", "done"}

# gh <group> <sub> that only read; None allows every subcommand of a group.
# Anything else, a known writer or an unknown name, is blocked. `api` is
# checked on its own (GET only), and `auth status` must not print the token.
GH_READ = {
    "pr": {"view", "list", "diff", "checks", "status"},
    "issue": {"view", "list", "status"},
    "run": {"view", "list", "watch", "download"},
    "workflow": {"view", "list"},
    "release": {"view", "list", "download"},
    "repo": {"view", "list", "clone"},
    "auth": {"status"},
    "secret": {"list"},  # names only, never values
    "variable": {"list"},
    "label": {"list"},
    "cache": {"list"},
    "ruleset": {"view", "list", "check"},
    "search": None,
    "status": None,
    "help": None,
    "version": None,
}
GH_FLAGS_WITH_VALUE = {"-R", "--repo", "--hostname"}

GIT_FLAGS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace",
                        "--config-env", "--exec-path"}

HOME = os.path.expanduser("~")
SECRET_PATH = re.compile(
    r"(?:^|/)(?:\.config/gh|\.config/gcloud|\.azure|\.ssh|\.kube)(?:/|$)"
    r"|(?:^|/)(?:\.docker/config\.json|\.claude/\.credentials\.json|\.git-credentials"
    r"|\.netrc|\.terraform\.d/credentials\.tfrc\.json)$"
    r"|^/proc/[^/]+/environ$"
)
# The same stores as paths, to test globs and search roots against.
SECRET_STORES = [
    *(f"{HOME}/{p}" for p in (
        ".config/gh", ".config/gcloud", ".azure", ".ssh", ".kube", ".docker/config.json",
        ".claude/.credentials.json", ".git-credentials", ".netrc", ".terraform.d/credentials.tfrc.json",
    )),
    "/proc/self/environ",
]
GLOB_CHARS = set("*?[")

# Recursive searchers: options that take a value, and those that give the
# pattern (so the first positional is a path, not the pattern).
SEARCHERS = {
    "grep": {"-e", "-f", "-m", "-A", "-B", "-C", "-d", "-D", "--regexp", "--file",
             "--max-count", "--after-context", "--before-context", "--context"},
    "rg": {"-e", "-f", "-g", "-t", "-T", "-m", "-A", "-B", "-C", "-j", "-M",
           "--regexp", "--file", "--glob", "--iglob", "--type", "--type-not",
           "--max-count", "--threads", "--max-columns"},
    "ag": {"-G", "-m", "-A", "-B", "-C", "--ignore-dir", "--file-search-regex"},
}
SEARCHERS |= {"egrep": SEARCHERS["grep"], "fgrep": SEARCHERS["grep"], "ack": SEARCHERS["ag"]}
PATTERN_FLAGS = {"-e", "-f", "--regexp", "--file"}
DOCKER_FLAGS_WITH_VALUE = {"-f", "--file", "-p", "--project-name", "--env-file", "--profile",
                           "--project-directory", "-c", "--context", "-H", "--host"}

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
    "--config", "--range", "--retry", "--retry-delay", "--output-document", "--url",
}
# Short options that take a value; in a run like -sXPOST the rest is the value.
SHORT_VALUE = {"curl": set("dFTXHouAebcmwxrKEyYzQCUt"), "wget": set("OoaeiBtTwQPlARDIXU")}
SHORT_BODY = {"curl": set("dFT"), "wget": set()}
WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# Local by host alone: any port, including a variable such as $PORT.
LOCAL_URL = re.compile(
    r"^(?:[a-z]+://)?(?:localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0)(?::[^/?#@]*)?(?:[/?#]|$)", re.I
)


class ParseError(Exception):
    pass


class Word(str):
    """A shell word; `expands` if it holds an unquoted or double-quoted
    `$var`, `${var}`, `$(...)` or backticks."""

    expands = False


VARIABLE = re.compile(r"\$[A-Za-z_0-9{@*#?$!]")


class Lexer:
    """Enough of the shell grammar to find every simple command a line runs.

    Quotes, backslashes and `\\<newline>` continuations are undone; `#` starts
    a comment only at the start of an unquoted word; heredoc bodies are data,
    not commands (an unquoted one still runs its `$(...)`); `$(...)`, `<(...)`
    and backticks outside single quotes are lexed as commands of their own.
    """

    def __init__(self, text: str):
        self.text, self.i = text, 0
        self.segments: list[list[str]] = []  # the simple commands, in order
        self.subs: list[list[str]] = []  # commands inside substitutions
        self.heredocs: list[tuple[str, bool, bool]] = []  # waiting for the next newline
        self.expands = False  # the word being read expands something

    def parse(self, until_paren: bool = False) -> "Lexer":
        t, words, buf, in_word, depth = self.text, [], [], False, 0

        def end_word():
            nonlocal buf, in_word
            if in_word:
                word = Word("".join(buf))
                word.expands = self.expands
                words.append(word)
            buf, in_word, self.expands = [], False, False

        def end_segment():
            nonlocal words
            end_word()
            if words:
                self.segments.append(words)
            words = []

        while self.i < len(t):
            c, i = t[self.i], self.i
            if c == "\\":
                if t.startswith("\n", i + 1) or t.startswith("\r\n", i + 1):
                    self.i += 2 if t[i + 1] == "\n" else 3
                    continue
                buf.append(t[i + 1 : i + 2] or "\\")
                in_word, self.i = True, i + 2
            elif c == "'":
                end = t.find("'", i + 1)
                if end == -1:
                    raise ParseError("an unterminated quote")
                buf.append(t[i + 1 : end])
                in_word, self.i = True, end + 1
            elif c == '"':
                self.i += 1
                self.double_quoted(buf)
                in_word = True
            elif c == "$" and t.startswith("((", i + 1):
                buf.append(self.arithmetic(i + 1))
                in_word = True
            elif c == "$" and t.startswith("(", i + 1):
                buf.append(self.substitution(i + 2))
                in_word = True
            elif c == "`":
                buf.append(self.backticks(i + 1))
                in_word = True
            elif t.startswith("((", i) and not in_word and not words:
                self.arithmetic(i)  # an (( ... )) command: no commands inside
            elif c == "#" and not in_word:
                end = t.find("\n", i)
                self.i = len(t) if end == -1 else end
            elif c in " \t\r":
                end_word()
                self.i += 1
            elif c == "\n":
                end_segment()
                self.i += 1
                self.read_heredocs()
            elif c in "<>" and t.startswith("(", i + 1):
                end_word()
                self.substitution(i + 2)
            elif t.startswith("<<", i) and not t.startswith("<<<", i):
                end_word()
                self.i += 2
                self.heredoc_start()
            elif c in "<>" or t.startswith("&>", i):
                end_word()
                op = re.match(r"&>>?|<<<|>>|<>|>&|<&|>\||[<>]", t[i:]).group()
                words.append(op)
                self.i += len(op)
            elif c == ")" and until_paren and depth == 0:
                end_segment()
                self.i += 1
                return self
            elif c in ";&|()":
                depth += {"(": 1, ")": -1}.get(c, 0)
                end_segment()
                self.i += 1
            else:
                self.expands |= bool(VARIABLE.match(t, i))
                buf.append(c)
                in_word, self.i = True, i + 1
        if until_paren:
            raise ParseError("an unterminated $(")
        end_segment()
        if self.heredocs:
            raise ParseError("a heredoc without its closing line")
        return self

    def arithmetic(self, start: int) -> str:
        """Skip `((...))` from its first `(`, so `<<` in it isn't a heredoc."""
        depth, i = 0, start
        while i < len(self.text):
            depth += {"(": 1, ")": -1}.get(self.text[i], 0)
            i += 1
            if depth == 0:
                self.expands, self.i = True, i
                return self.text[start - 1 : i]
        raise ParseError("an unterminated $((")

    def substitution(self, start: int) -> str:
        """Lex a $( or <( body from `start` to its `)`; returns the raw text."""
        inner = Lexer(self.text)
        inner.i = start
        inner.parse(until_paren=True)
        self.expands = True
        self.subs += inner.segments + inner.subs
        raw, self.i = self.text[start - 2 : inner.i], inner.i
        return raw

    def backticks(self, start: int) -> str:
        end = start
        while end < len(self.text) and self.text[end] != "`":
            end += 2 if self.text[end] == "\\" else 1
        if end >= len(self.text):
            raise ParseError("an unterminated backtick")
        inner = Lexer(self.text[start:end]).parse()
        self.expands = True
        self.subs += inner.segments + inner.subs
        self.i = end + 1
        return self.text[start - 1 : end + 1]

    def double_quoted(self, buf: list[str], closing: bool = True) -> None:
        """From just inside a double quote to past its end (or to the end of
        the text, for an unquoted heredoc body)."""
        t = self.text
        while self.i < len(t):
            c, i = t[self.i], self.i
            if c == "\\" and t[i + 1 : i + 2] in ("$", "`", '"', "\\", "\n"):
                buf.append(t[i + 1] if t[i + 1] != "\n" else "")
                self.i += 2
            elif c == '"' and closing:
                self.i += 1
                return
            elif c == "$" and t.startswith("(", i + 1):
                buf.append(self.substitution(i + 2))
            elif c == "`":
                buf.append(self.backticks(i + 1))
            else:
                self.expands |= bool(VARIABLE.match(t, i))
                buf.append(c)
                self.i += 1
        if closing:
            raise ParseError("an unterminated quote")

    def heredoc_start(self) -> None:
        t = self.text
        strip = t.startswith("-", self.i)
        self.i += strip
        while self.i < len(t) and t[self.i] in " \t":
            self.i += 1
        m = re.match(r"""(?:[^\s;&|()<>'"\\]|\\.|'[^']*'|"[^"]*")+""", t[self.i :])
        if not m:
            raise ParseError("a heredoc without a delimiter")
        raw = m.group()
        self.heredocs.append((re.sub(r"""['"\\]""", "", raw), raw != re.sub(r"""['"\\]""", "", raw), strip))
        self.i += len(raw)

    def read_heredocs(self) -> None:
        t = self.text
        for delimiter, quoted, strip in self.heredocs:
            start = self.i
            while self.i < len(t):
                end = t.find("\n", self.i)
                end = len(t) if end == -1 else end
                line = t[self.i : end].rstrip("\r")
                self.i = end + 1
                if (line.lstrip("\t") if strip else line) == delimiter:
                    break
            else:
                raise ParseError("a heredoc without its closing line")
            if not quoted:
                body = Lexer(t[start : self.i])
                body.double_quoted([], closing=False)
                self.subs += body.subs
        self.heredocs = []


def check_command(command: str, persona: str, cwd: str = "") -> str | None:
    """Why a Bash command is blocked for this persona, or None to allow it."""
    cwd = cwd or os.getcwd()
    try:
        lexer = Lexer(command).parse()
    except ParseError as err:
        return f"the hook can't read {err} here; write the command more plainly"
    for words in lexer.subs:
        if reason := check_words(words, persona, cwd):
            return reason
    for words in lexer.segments:
        if words[0] in ("cd", "pushd") and len(words) > 1:
            cwd = resolve(words[1], cwd)
        if reason := check_words(words, persona, cwd):
            return reason
    return None


def check_words(words: list[str], persona: str, cwd: str) -> str | None:
    text = text_words(words)
    for i, word in enumerate(words):
        if i not in text and " " not in word and secret_path(word, cwd):
            return f"`{word}` is a credentials path"
    command = unwrap(words)
    if command is None:
        return "dumping the environment shows its secrets"
    if not command:
        return None
    offset = len(words) - len(command)
    paths = [w for i, w in enumerate(words) if i > offset and i not in text]
    words, name, args = command, os.path.basename(command[0]), command[1:]

    if name == "eval":
        return check_command(" ".join(args), persona, cwd)
    if name in SHELLS:
        for i, arg in enumerate(args[:-1]):
            if re.fullmatch(r"-[a-z]*c[a-z]*", arg):
                return check_command(args[i + 1], persona, cwd)
        if reads_stdin(args):
            return f"`{name}` reading commands from stdin can't be checked; pass a script file or -c"
        return None
    if name == "printenv" or (name in ("set", "export") and args in ([], ["-p"])):
        return "dumping the environment shows its secrets"
    if name == "git":
        return check_git(args, persona)
    if name == "gh":
        return check_gh(args)
    if name in ("curl", "wget"):
        return check_upload(name, args)
    if name in SEARCHERS or name == "find":
        for root in search_roots(name, args):
            if secret_ancestor(root, cwd):
                return f"a recursive search from `{root}` reaches a credentials store"
    if (name == "docker" and positionals(args, DOCKER_FLAGS_WITH_VALUE)[:1] == ["compose"]
            and "config" in positionals(args, DOCKER_FLAGS_WITH_VALUE)[1:]) or (
            name == "docker-compose" and "config" in positionals(args, DOCKER_FLAGS_WITH_VALUE)):
        return "`docker compose config` prints the values from `.env`"
    if name in READERS and any(env_file(a) for a in paths):
        return "`.env` files hold secrets"
    if "<" in words and any(env_file(words[i + 1]) for i, w in enumerate(words[:-1]) if w == "<"):
        return "`.env` files hold secrets"
    return None


def reads_stdin(args: list[str]) -> bool:
    """A shell with no -c runs stdin unless given a script, and always with -s."""
    skip = False
    for arg in args:
        if skip:
            skip = False
        elif arg in ("-o", "+o", "-O", "+O", "--rcfile", "--init-file") or arg in REDIRECTS:
            skip = True  # its value, or the redirect's target
        elif arg == "--":
            continue
        elif arg.startswith(("-", "+")):
            if re.fullmatch(r"-[a-zA-Z]*s[a-zA-Z]*", arg):
                return True
        else:
            return False  # the script
    return True


def text_words(words: list[str]) -> set[int]:
    """Indexes of words that are text, not paths: a `git commit` message or
    message file, and a search's pattern."""
    command = unwrap(words) or []
    if not command:
        return set()
    offset, name, found = len(words) - len(command), os.path.basename(command[0]), set()
    if name == "git" and next(iter(positionals(command[1:], GIT_FLAGS_WITH_VALUE)), None) == "commit":
        for i, word in enumerate(command):
            if word in ("-m", "--message", "-F", "--file"):
                found.add(offset + i + 1)
            elif re.match(r"-[mF].|--(?:message|file)=", word):
                found.add(offset + i)
    elif name in SEARCHERS:
        for i, word in enumerate(command):
            if word in ("-e", "--regexp"):
                found.add(offset + i + 1)
            elif re.match(r"-e.|--regexp=", word):
                found.add(offset + i)
        if not found and not PATTERN_FLAGS & set(command):
            skip = False
            for i, word in enumerate(command[1:], 1):
                if skip:
                    skip = False
                elif word in SEARCHERS[name]:
                    skip = True
                elif not word.startswith("-"):
                    found.add(offset + i)  # the pattern
                    break
    return found


def unwrap(words: list[str]) -> list[str] | None:
    """The command behind assignments, keywords and wrappers like env, sudo, timeout.

    None means a bare `env`, which prints the environment.
    """
    words = list(words)
    while words:
        head = os.path.basename(words[0])
        if head in KEYWORDS or re.match(r"[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words.pop(0)
        elif head in WRAPPERS:
            words.pop(0)
            while words and words[0].startswith("-") and words[0] != "-":
                if words.pop(0) in WRAPPERS[head] and words:
                    words.pop(0)  # the option's value
            if head == "env":
                while words and re.match(r"[A-Za-z_][A-Za-z0-9_]*=", words[0]):
                    words.pop(0)
                if not words:
                    return None
            if head == "timeout":
                words[:1] = []  # the duration
        elif head == "mise" and len(words) > 1 and words[1] in ("exec", "x") and "--" in words:
            words = words[words.index("--") + 1 :]
        else:
            break
    return words


def check_git(args: list[str], persona: str) -> str | None:
    sub = next(iter(positionals(args, GIT_FLAGS_WITH_VALUE)), None)
    if sub in ("push", "send-email"):
        return f"`git {sub}` acts on the remote; the lead ships"
    if sub and sub.startswith("credential"):
        return "`git credential` hands out stored credentials"
    if persona not in COMMITTERS and changes_history(sub, args):
        return f"the {persona or 'unknown'} persona doesn't commit or change history; only the developer does"
    return None


def changes_history(sub: str | None, args: list[str]) -> bool:
    """`git <sub>` makes commits or moves branches, tags, stashes or refs."""
    if sub in ("commit", "merge", "rebase", "cherry-pick", "revert", "am", "commit-tree", "reset", "update-ref"):
        return True
    rest = args[args.index(sub) + 1 :] if sub in args else []
    if sub == "tag":
        listing = {"-l", "--list"} & set(rest) or not any(
            not a.startswith("-") or a in ("-d", "--delete", "-a", "-s", "-f", "-m", "-F") for a in rest
        )
        return not listing
    if sub == "stash":
        action = next((a for a in rest if not a.startswith("-")), "push")
        return action not in ("list", "show")
    return False


def check_gh(args: list[str]) -> str | None:
    positional = positionals(args, GH_FLAGS_WITH_VALUE)
    if not positional:
        return None
    group, sub = positional[0], (positional[1] if len(positional) > 1 else "")
    if group == "api":
        return check_gh_api(args)
    allowed = GH_READ.get(group, set())
    if allowed is not None and sub not in allowed:
        return f"`gh {' '.join(positional[:2])}` isn't on the read-only list; ask the lead"
    if group == "auth" and any(a == "--show-token" or re.fullmatch(r"-[a-zA-Z]*t[a-zA-Z]*", a) for a in args):
        return "`gh auth status --show-token` prints the token"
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
    remote = not urls or not all(LOCAL_URL.match(u) for u in urls)
    if remote and sending:
        return "sending data off this machine; only localhost is allowed"
    if remote and any(getattr(a, "expands", False) for a in args):
        return "a request off this machine with a variable or command in it can carry a secret out"
    return None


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
    """A path into a credential store, or a glob that could reach one."""
    resolved = resolve(path, cwd)
    if SECRET_PATH.search(path) or SECRET_PATH.search(resolved):
        return True
    if not GLOB_CHARS & set(path):
        return False
    parts = resolved.split("/")
    return any(
        len(parts) >= len(store.split("/"))
        and all(fnmatch.fnmatchcase(name, glob) for name, glob in zip(store.split("/"), parts))
        for store in SECRET_STORES
    )


def secret_ancestor(path: str, cwd: str) -> bool:
    """A directory a recursive search from would reach a credential store."""
    root = resolve(path, cwd).rstrip("/")
    return secret_path(path, cwd) or any(store.startswith(root + "/") for store in SECRET_STORES)


def env_file(path: str) -> bool:
    """`.env`, `.env.local` and the like, or a glob matching one; never `.env.example`."""
    base = os.path.basename(path.rstrip("/"))
    if base == ".env.example":
        return False
    if re.fullmatch(r"\.env(?:\..+)?", base):
        return True
    return bool(GLOB_CHARS & set(base)) and any(fnmatch.fnmatchcase(f, base) for f in (".env", ".env.local"))


def search_roots(name: str, args: list[str]) -> list[str]:
    """Where a recursive search starts; [] when this one doesn't recurse."""
    if name == "find":
        if not {"-exec", "-execdir", "-ok", "-okdir"} & set(args):
            return []
        roots = []
        for arg in args:
            if arg.startswith(("-", "(", "!")):
                break
            roots.append(arg)
        return roots or ["."]
    if name in ("grep", "egrep", "fgrep") and not any(
        a in ("--recursive", "--dereference-recursive", "--directories=recurse")
        or re.fullmatch(r"-[a-zA-Z]*[rR][a-zA-Z]*", a)
        for a in args
    ):
        return []
    roots = positionals(args, SEARCHERS[name])
    if not PATTERN_FLAGS & set(args) and not any(re.match(r"--(?:regexp|file)=", a) for a in args):
        roots = roots[1:]
    return roots or ["."]


def check_file_tool(tool: str, tool_input: dict, cwd: str) -> str | None:
    """Read/Grep/Glob: the paths they read or list (never Grep's regex)."""
    keys = {"Read": ("file_path",), "Grep": ("path", "glob"), "Glob": ("pattern", "path")}
    for key in keys.get(tool, ()):
        value = tool_input.get(key)
        if value is None or value == "":
            continue
        if not isinstance(value, str):
            return f"the hook can't read a non-text `{key}`"
        if secret_path(value, cwd):
            return f"`{value}` is a credentials path"
        if env_file(value):
            return "`.env` files hold secrets"
    if tool == "Grep":
        root = tool_input.get("path") or cwd
        if isinstance(root, str) and secret_ancestor(root, cwd):
            return f"a search from `{root}` reaches a credentials store"
    return None


def check(event: object, persona: str) -> str | None:
    """Why this tool call is blocked for the persona, or None to allow it."""
    if not isinstance(event, dict):
        return "the hook input isn't a JSON object"
    tool = event.get("tool_name", "")
    tool_input = event.get("tool_input") or {}
    cwd = event.get("cwd") or os.getcwd()
    if not isinstance(tool_input, dict) or not isinstance(cwd, str):
        return "the hook can't read this tool call"
    if tool == "Bash":
        command = tool_input.get("command") or ""
        if not isinstance(command, str):
            return "the hook can't read a non-text command"
        return check_command(command, persona, cwd)
    return check_file_tool(tool, tool_input, cwd)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    persona = argv[0] if argv else ""
    try:
        event = json.load(sys.stdin)
    except ValueError:
        print("Blocked by persona-guard: unreadable hook input.", file=sys.stderr)
        return 2
    try:
        reason = check(event, persona)
    except Exception as err:  # a crash would exit 1, which lets the call run
        reason = f"persona-guard error ({type(err).__name__}: {err})"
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
