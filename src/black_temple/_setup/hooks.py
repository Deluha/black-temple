"""The scripts the settings start: hooks and the status line.

A script that is missing is reported as an error, so a command is read only as far as it is certain
which of its words is a script; everything else is passed over.
"""

from __future__ import annotations

import json
import posixpath
import re
import shlex
from itertools import dropwhile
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
_REDIRECTIONS = frozenset("<>")
_ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
# Words after which the shell still expects a command.
_PREFIXES = frozenset(
    ("if", "elif", "then", "else", "while", "until", "do", "!", "{", "exec", "time", "nohup", "env")
)
_TESTS = frozenset(("[", "[[", "test"))
_INTERPRETER = re.compile(
    r"(?:(?:ba|da|z|k)?sh|python[\d.]*|node|tsx|ts-node|ruby|perl|pwsh|powershell|uv|deno|bun)"
    r"(?:\.exe)?|source|\."
)
_RUNNERS = frozenset(("uv", "deno", "bun"))
_SCRIPT_SUFFIXES = (
    *(".sh", ".bash", ".zsh", ".py", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".ps1"),
)
_PROJECT = re.compile(r"\$(?:CLAUDE_PROJECT_DIR|\{CLAUDE_PROJECT_DIR\})/+(.+)", re.DOTALL)
_NOT_LITERAL = frozenset("$`*?[]{}\n")
# Installed, not committed: absent from a fresh checkout without anything being wrong.
_INSTALLED = frozenset(("node_modules", ".venv", "venv"))


class StartedScript(NamedTuple):
    """A script of the repository that the settings start."""

    key: str
    path: str
    line: int
    guarded: bool
    """Whether the same command tests the path (``[ -f x.sh ] && x.sh``), so it may be missing."""


def started_scripts(text: str) -> list[StartedScript]:
    """Return the scripts named by ``text``, the content of the settings file.

    Raises:
        SetupError: The text is not JSON. The message holds no content, which may be a secret.
    """
    return [
        StartedScript(key, path, _line_of(text, posixpath.basename(path)), guarded)
        for key, hook in _hooks(_parse(text))
        for path, guarded in _scripts(hook)
    ]


def _parse(text: str) -> object:
    # "from None": the original error carries the whole text and may quote it.
    try:
        settings: object = json.loads(text)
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


def _scripts(hook: dict[str, object]) -> Iterator[tuple[str, bool]]:
    """Yield the path of each script a hook starts, and whether the command tests that path."""
    command, args = hook.get("command"), hook.get("args")
    if not isinstance(command, str) or len(command) > _MAX_COMMAND:
        return
    if isinstance(args, list):  # started without a shell: every element is one word
        commands = [[command, *(arg for arg in args if isinstance(arg, str))]]
    elif hook.get("shell") == "powershell":  # other quoting rules
        return
    else:
        commands = [list(dropwhile(_is_prefix, words)) for words in _simple_commands(command)]
    names = {words[0] for words in commands if words}
    relative = names.isdisjoint(("cd", "pushd"))  # else relative to an unknown directory
    tested = {
        _path(word, relative=relative)
        for words in commands
        # "[[ -n x && -f y ]]" is cut at its "&&", which leaves "-f y ]]".
        if words and (words[0] in _TESTS or words[0].startswith("-"))
        for word in words[1:]
    }
    for words in commands:
        for word in _started_words(words):
            path = _path(word, relative=relative)
            if path is not None:
                yield path, path in tested


def _is_prefix(word: str) -> bool:
    return word in _PREFIXES or _ASSIGNMENT.match(word) is not None


def _simple_commands(command: str) -> list[list[str]]:
    """Split a shell command line into simple commands, without operators and redirections.

    Empty when it cannot be split, or holds a construct this does not follow.
    """
    lexer = shlex.shlex(command.replace("\\\n", " "), posix=True, punctuation_chars=_OPERATORS)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:  # an unclosed quotation
        return []
    if any("<<" in word or word.startswith("#") or word == "case" for word in tokens):
        return []
    commands: list[list[str]] = [[]]
    redirected = False
    for token in tokens:
        if token and set(token) <= set(_OPERATORS):
            redirected = not _REDIRECTIONS.isdisjoint(token)
            if not redirected:
                # What follows "$(...)" is an argument: the empty word takes the command's place.
                commands.append([""] if token.endswith(")") else [])
        elif redirected:
            redirected = False
        else:
            commands[-1].append(token)
    return commands


def _started_words(words: list[str]) -> Iterator[str]:
    """Yield the command word, and the script handed to an interpreter anywhere in the command."""
    yield from words[:1]
    interpreter = ""
    for word in words:
        if interpreter and not word.startswith("-"):
            if word == "run" and interpreter in _RUNNERS:
                continue
            # With a space it is code (bash -c "..."), not a path.
            if word.endswith(_SCRIPT_SUFFIXES) and " " not in word:
                yield word
            interpreter = ""
        elif word.startswith("-m"):  # python -m module: what follows are the module's arguments
            interpreter = ""
        name = posixpath.basename(word)
        if _INTERPRETER.fullmatch(name):
            interpreter = name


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


def _line_of(text: str, name: str) -> int:
    return text.count("\n", 0, max(text.find(name), 0)) + 1
