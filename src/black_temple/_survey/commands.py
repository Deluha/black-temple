"""Commands in the guidance that name a script or a target the repository does not have."""

from __future__ import annotations

import json
import re
from functools import cached_property
from typing import TYPE_CHECKING

from black_temple._findings import UNKNOWN_COMMAND, finding, shorten
from black_temple._setup.markdown import code_lines, code_spans

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from black_temple._findings import Finding
    from black_temple._survey.context import Context, Disk

_SEPARATOR = re.compile(r"&&|[;|]")
# Anything else is a placeholder, a quotation or an option.
_NAME = re.compile(r"[./@+]*\w[\w.:/@+-]*")
# Options of make whose value is the next word, which would be taken for the target.
_MAKE_OPTIONS = frozenset(
    ("-C", "-f", "-I", "-j", "-l", "-o", "-W", "--directory", "--file", "--makefile")
)
_MAKEFILES = ("Makefile", "makefile", "GNUmakefile")
_INCLUDES = frozenset(("include", "-include", "sinclude"))


def unknown_commands(context: Context) -> Iterator[Finding]:
    """Yield ``npm run``, ``make`` and ``python`` commands that name something absent."""
    declared = _Declared(context.disk)
    for guide in context.guides:
        for line, words in _commands(guide.text):
            message = None
            match words:
                case ["npm", "run" | "run-script" as run, name, *_] if _NAME.fullmatch(name):
                    if declared.scripts is not None and name not in declared.scripts:
                        message = f"`npm {run} {shorten(name)}` names no script of a package.json"
                case ["make", *arguments] if target := _make_target(arguments):
                    if declared.targets is not None and target not in declared.targets:
                        message = f"`make {shorten(target)}` names no target of a makefile"
                case [("python" | "python3") as python, name, *_]:
                    if (
                        name.endswith(".py")
                        and _NAME.fullmatch(name)
                        and not context.disk.names_a_file(guide.base, name)
                    ):
                        message = f"`{python} {shorten(name)}` names no file"
            if message:
                message += "; correct the command or add what it names"
                yield finding(UNKNOWN_COMMAND, guide.path, line, message)


def _commands(text: str) -> Iterator[tuple[int, list[str]]]:
    """Yield the line and the words of every command written as code."""
    for line, code in (*code_spans(text), *code_lines(text)):
        for command in _SEPARATOR.split(code.strip().removeprefix("$ ")):
            words = command.split()
            yield line, words[2:] if words[:2] == ["uv", "run"] else words


def _make_target(arguments: list[str]) -> str | None:
    """Return the one target of a ``make`` command; None for several, which may be prose."""
    if not _MAKE_OPTIONS.isdisjoint(arguments):
        return None
    targets = [word for word in arguments if not word.startswith("-") and "=" not in word]
    return targets[0] if len(targets) == 1 and _NAME.fullmatch(targets[0]) else None


class _Declared:
    """The scripts and targets the repository declares; None when they cannot be told."""

    def __init__(self, disk: Disk) -> None:
        self._disk = disk

    @cached_property
    def scripts(self) -> frozenset[str] | None:
        found: set[str] = set()
        for text in self._texts(lambda name: name == "package.json"):
            try:
                package = json.loads(text or "")
            except (ValueError, RecursionError):
                return None
            scripts = package.get("scripts") if isinstance(package, dict) else None
            found.update(scripts if isinstance(scripts, dict) else ())
        return frozenset(found)

    @cached_property
    def targets(self) -> frozenset[str] | None:
        found: set[str] = set()
        for text in self._texts(lambda name: name in _MAKEFILES or name.endswith(".mk")):
            targets = None if text is None else _targets(text)
            if targets is None:
                return None
            found |= targets
        return frozenset(found)

    def _texts(self, wanted: Callable[[str], bool]) -> Iterator[str | None]:
        for path in self._disk.paths:
            if wanted(path.rpartition("/")[2]):
                yield self._disk.read_if_possible(path)


def _targets(text: str) -> set[str] | None:
    """Return the targets a makefile spells out; None when it may well have others."""
    found: set[str] = set()
    for line in text.replace("\\\n", " ").split("\n"):
        if line.startswith(("\t", "#")):
            continue
        first = next(iter(line.split(maxsplit=1)), "")
        # A function call may write any rule.
        if first in _INCLUDES or first.startswith(("$(", "${")):
            return None
        names, colon, rest = line.partition(":")
        if not colon or "=" in names or rest.startswith(("=", ":=")):
            continue
        if "%" in names or "$" in names or ".DEFAULT" in names.split():
            return None
        found.update(names.replace("&", " ").split())
    return found
