"""The scripts the settings start: hooks and the status line.

A missing script is reported as an error, so a command counts only when its shape is understood in
full; everything else is passed over. Missing one is acceptable, a false error is not.
"""

from __future__ import annotations

import json
import posixpath
import re
import shlex
from itertools import dropwhile, takewhile
from typing import TYPE_CHECKING, NamedTuple

from black_temple._errors import SetupError
from black_temple._setup.markdown import target_path

if TYPE_CHECKING:
    from collections.abc import Iterator

SETTINGS = ".claude/settings.json"
"""The settings file, relative to the root."""

# Linux starts no longer command, and shlex takes quadratic time on a long word.
_MAX_COMMAND = 128 * 1024
_OPERATORS = "();<>|&\n"
# Where a redirection starts in such a run, which may hold the operator before it as well: "||>".
_REDIRECTION = re.compile(r"&?>|<")
# What shlex splits wrongly: arrays, process substitution, arithmetic, glob groups, backticks, and
# quoted operators, which it returns like real ones. Also a new value for the project's directory.
_UNCLEAR = re.compile(r"""[=<>(?*+@!]\(|`|\\[();<>|&]|(["'])[();<>|&\n]+\1|CLAUDE_PROJECT_DIR=""")
# Words after which the shell still expects a command. A number is the time given to timeout, or the
# descriptor of a redirection. A setting cut inside "${X:-a b}" is no prefix: more of it follows.
_PREFIX = re.compile(
    r"if|elif|then|else|while|until|do|!|\{|exec|time|nohup|command|builtin|(?:/usr/bin/)?env"
    r"|timeout|\d+(?:\.\d+)?[smhd]?|[A-Za-z_]\w*=(?:[^$]|\$(?!\{)|\$\{[^}]*\})*"
)
_RUN = (["uv", "run"], ["poetry", "run"])
_RUN_OPTION = re.compile(r"-[qs]|--(?:quiet|frozen|no-sync|locked|script)")
# Each interpreter with what may stand before its script: options known to take no value.
_INTERPRETERS = (
    (re.compile(r"(?:ba|da|z|k)?sh|source|\."), re.compile(r"-[eux]+")),
    (re.compile(r"python[\d.]*"), re.compile(r"-[uBIEsSO]+")),
    (re.compile(r"deno"), re.compile(r"run|-A|--allow-[a-z-]+")),
    (re.compile(r"bun"), re.compile(r"run")),
    (re.compile(r"node|tsx|ts-node|ruby|perl|pwsh|powershell"), re.compile(r"(?!)")),
)
_SCRIPT_SUFFIXES = (
    *(".sh", ".bash", ".zsh", ".py", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".ps1"),
)
# After these a relative path starts from an unknown directory.
_MOVES = frozenset(("cd", "pushd", "eval"))
# These neither test for a file nor create one, redirections aside. The empty name is that of a
# command of assignments only, and of what follows a "$(...)".
_HARMLESS = frozenset(
    ("", "set", "export", "echo", "printf", "cat", "jq", "grep", "mkdir", "true", ":", "umask")
)
# These take no script's place: they do nothing, set up the shell, end the command or close a
# construct. "echo" and "printf" could, but are exempt by decision: they usually report the failure.
# The empty name is that of a command of prefixes only, and of a ")" with nothing behind it.
_NO_FALLBACK = frozenset(
    (
        *("", "true", ":", "echo", "printf", "set", "export", "umask", "exit", "false"),
        *("fi", "done", "}"),
    )
)
# The prefixes that act on a result: from the first on, a fallback needs no "||" before it.
# An "elif" always follows an "if".
_TESTS = frozenset(("if", "while", "until", "!"))
# A "$(...)", which can run anything. Unquoted it is split, and the word before it ends in "$".
_SUBSTITUTION = re.compile(r"\$(?:\(|\Z)")
# The result of an earlier command.
_STATUS = re.compile(r"\$\{?\?")
_PROJECT = re.compile(r"\$(?:CLAUDE_PROJECT_DIR|\{CLAUDE_PROJECT_DIR\})/+(.+)", re.DOTALL)
# Expanded by a shell, or a sign of a setting or a whole command line, which may hold a secret.
_NOT_LITERAL = frozenset("$`*?[]{}%= \t\r\n")
# Installed or generated, not committed: absent from a fresh checkout without anything being wrong.
_INSTALLED = frozenset(
    (
        *("node_modules", "vendor", ".venv", "venv", ".env", "env", ".tox", ".nox"),
        *("__pypackages__", "build", "dist", "target", "out", "_build", ".build", "bazel-bin"),
        *("Pods", ".pixi"),
    )
)
# A string of a JSON text, and the colon that makes it a key. An unclosed one matches as well, else
# the search would start again at every quotation mark in it.
_STRING = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"?(\s*:)?')


class StartedScript(NamedTuple):
    """A script of the repository that the settings start."""

    key: str
    path: str
    line: int
    guarded: bool
    """Whether it may be missing without anything being wrong.

    An earlier part of the command may test for it or create it: any part that names the script, and
    any command but the few known to do neither. Or a later command may take its place, as
    ``_Start.replaced`` says. Or the settings turn all hooks off.
    """


class _Text(NamedTuple):
    """A string of the settings and the line it stands on."""

    line: int
    text: str


class _Command(NamedTuple):
    """A simple command: its words, the files its redirections name, and the operator before it."""

    words: list[str]
    files: list[str]
    operator: str


class _Start(NamedTuple):
    """What a simple command starts."""

    words: list[str]
    """Its words without prefixes."""
    script: str
    """The word that is its script, empty when none certainly is."""
    replaced: bool
    """Whether a later command may take the script's place when it fails.

    It stands after a later ``||``, ``&& exit`` or command with a ``$?``, or anywhere later if one
    of ``_TESTS`` stands before the script. Any command may, but a second try of the script and the
    few known to replace nothing; these may as well when they hold a ``$(...)``.
    """


def started_scripts(text: str) -> list[StartedScript]:
    """Return the scripts named by ``text``, the content of the settings file.

    Raises:
        SetupError: The text is not JSON. The message holds no content, which may be a secret.
    """
    settings = _parse(text)
    # This turns the status line off as well. Personal settings may turn both on again.
    disabled = _table(settings).get("disableAllHooks") is True
    return [
        StartedScript(key, path, line, disabled or guarded)
        for key, hook in _hooks(settings)
        for path, line, guarded in _scripts(hook)
    ]


def started_commands(text: str) -> list[str]:
    """Return every command in ``text``, the content of the settings file, and its arguments.

    Raises:
        SetupError: The text is not JSON. The message holds no content, which may be a secret.
    """
    return [text for _, hook in _hooks(_parse(text)) for _, text in _command_texts(hook)]


def _parse(text: str) -> object:
    """Return the settings, with its line and a colon put before every string but the keys."""
    line, end = 1, 0

    def number(string: re.Match[str]) -> str:
        nonlocal line, end
        line += text.count("\n", end, string.start())
        end = string.start()
        return string[0] if string[1] else f'"{line}:{string[0][1:]}'

    # "from None": the original error carries the whole text and may quote it.
    try:
        settings: object = json.loads(_STRING.sub(number, text))
    except json.JSONDecodeError as err:
        message = f"{SETTINGS}:{err.lineno} is not valid JSON. Correct it and run again."
        raise SetupError(message) from None
    except (ValueError, RecursionError):  # a number too long, or nesting too deep, for Python
        message = f"{SETTINGS} cannot be read: a value is too long or nested too deeply."
        raise SetupError(message) from None
    return settings


def _hooks(settings: object) -> Iterator[tuple[str, dict[str, object]]]:
    """Yield each configured command with its key; an unexpected shape counts as empty."""
    for event, groups in _table(_table(settings).get("hooks")).items():
        for group in _items(groups):
            for hook in _items(_table(group).get("hooks")):
                yield f"hooks.{event}", _table(hook)
    yield "statusLine", _table(_table(settings).get("statusLine"))


def _table(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _items(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _texts(values: list[object]) -> list[_Text]:
    parts = [value.partition(":") for value in values if isinstance(value, str)]
    return [_Text(int(line), text) for line, _, text in parts]


def _command_texts(hook: dict[str, object]) -> list[_Text]:
    """Return the command of a hook and its arguments."""
    return _texts([hook.get("command"), *_items(hook.get("args"))])


def _scripts(hook: dict[str, object]) -> Iterator[tuple[str, int, bool]]:
    """Yield path, line and guard of each script a hook starts."""
    texts = _command_texts(hook)
    guarded = False
    relative = True
    named: set[str] = set()
    commands = _commands(hook, [text for _, text in texts])
    for (words, files, _), start in zip(commands, _starts(commands), strict=True):
        path = _path(start.script, relative=relative)
        if path is not None:
            line = next((line for line, text in texts if text == start.script), texts[0].line)
            known = not named.isdisjoint((path, posixpath.basename(path)))
            yield path, line, guarded or start.replaced or known
        name = start.words[0] if start.words else ""
        relative = relative and name not in _MOVES
        # A sourced script can do anything to this shell, such as change its directory.
        harmless = name in _HARMLESS or (path is not None and name not in {".", "source"})
        computed = any("$(" in word for word in words) or any("$" in file for file in files)
        guarded = guarded or computed or not harmless
        # Where the path is not certain ("F=x/a.sh", "> a.sh"), its last part has to do.
        named.update(_path(w, relative=True) or posixpath.basename(w) for w in words + files)


def _starts(commands: list[_Command]) -> list[_Start]:
    """Return what each command starts, read from the end, where the fallbacks stand."""
    starts = []
    # Where a construct ends is not worked out: in doubt, all that follows a test belongs to it.
    first_test = next(
        (
            index
            for index, command in enumerate(commands)
            if any(word in _TESTS for word in takewhile(_PREFIX.fullmatch, command.words))
        ),
        len(commands),
    )
    # What may be a fallback, None if its path is unknown: with a "||", "&& exit" or "$?" between it
    # and the command at hand, and still without one.
    fallbacks: set[str | None] = set()
    later: set[str | None] = set()
    for index, command in reversed(list(enumerate(commands))):
        words = list(dropwhile(_PREFIX.fullmatch, command.words))
        script = _script_word(words)
        # A second try of the same script is no fallback, as far as its path shows that it is one.
        path = _path(script, relative=True)
        replaced = not fallbacks <= {path} or (index >= first_test and not later <= {path})
        starts.append(_Start(words, script, replaced))
        # A "$?" tests what stands before it, for what stands behind it: not for its own command.
        if any(map(_STATUS.search, command.words)):
            fallbacks |= later
            later.clear()
        # Behind a ")" stands an empty word; a command may follow it: "if (x/a.sh) then tool; fi".
        name = next((word for word in command.words if word and not _PREFIX.fullmatch(word)), "")
        # All words, as an assignment counts as a prefix: 'V="$(tool)"'.
        if any(map(_SUBSTITUTION.search, command.words + command.files)):
            later.add(None)
        elif name not in _NO_FALLBACK:
            later.add(path)
        # What follows "&& exit" runs only on failure, as after a "||". Which part either belongs to
        # is not worked out: in doubt, the script has a fallback.
        if "||" in command.operator or (name == "exit" and "&&" in command.operator):
            fallbacks |= later
            later.clear()  # adding them again at every "||" would take quadratic time
    return starts[::-1]


def _commands(hook: dict[str, object], texts: list[str]) -> list[_Command]:
    """Return the simple commands of a hook, whose command and arguments are ``texts``."""
    if not isinstance(hook.get("command"), str) or len(texts[0]) > _MAX_COMMAND:
        return []
    if isinstance(hook.get("args"), list):  # started without a shell: every element is one word
        return [_Command(texts, [], "")]
    if any(shell.text == "powershell" for shell in _texts([hook.get("shell")])):
        return []  # other quoting rules
    return _simple_commands(texts[0])


def _simple_commands(command: str) -> list[_Command]:
    """Split a shell command line into simple commands.

    Empty when it cannot be split, or holds a construct this does not follow.
    """
    command = command.replace("\\\n", "")
    if _UNCLEAR.search(command):
        return []
    lexer = shlex.shlex(command, posix=True, punctuation_chars=_OPERATORS)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:  # an unclosed quotation
        return []
    if any("<<" in word or word.startswith("#") or word == "case" for word in tokens):
        return []
    commands = [_Command([], [], "")]
    redirected = False
    for token in tokens:
        if token and set(token) <= set(_OPERATORS):
            operator = _REDIRECTION.split(token, maxsplit=1)[0]
            redirected = operator != token
            if operator:
                # What follows "$(...)" is an argument: the empty word takes the command's place.
                commands.append(_Command([""] if operator.endswith(")") else [], [], operator))
        elif redirected:
            commands[-1].files.append(token)
            redirected = False
        else:
            commands[-1].words.append(token)
    return commands


def _script_word(words: list[str]) -> str:
    """Return the word that is the script a simple command starts, empty when none certainly is.

    Without a script's suffix only the command word counts, and only under ``.claude/``.
    Elsewhere it may be a built or installed program or, after a stray space or ``;``, a secret.
    """
    rest = words
    npx = words[:1] == ["npx"]  # by itself it takes "x/a.js" for a package
    if npx:
        rest = words[1:]
    elif words[:2] in _RUN:
        rest = list(dropwhile(_RUN_OPTION.fullmatch, words[2:]))
    name = posixpath.basename(rest[0]).removesuffix(".exe") if rest else ""
    options = next((after for names, after in _INTERPRETERS if names.fullmatch(name)), None)
    if options is not None:
        rest = list(dropwhile(options.fullmatch, rest[1:]))
    elif npx:
        return ""
    script = rest[0] if rest else ""
    if script.endswith(_SCRIPT_SUFFIXES):
        return script
    path = _path(script, relative=True) if rest is words else None
    return script if path is not None and path.startswith(".claude/") else ""


def _path(word: str, *, relative: bool) -> str | None:
    """Return the path in the repository that ``word`` certainly names, else None."""
    if in_project := _PROJECT.fullmatch(word):
        word = in_project[1]
    elif not relative or "/" not in word:
        return None
    if not _NOT_LITERAL.isdisjoint(word):
        return None
    path = target_path("", word)
    return None if path is None or not _INSTALLED.isdisjoint(path.split("/")) else path
