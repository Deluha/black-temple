"""The judges: what a good outcome of a trial is, decided without asking a model."""

from __future__ import annotations

import enum
import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from fnmatch import fnmatchcase
from types import MappingProxyType
from typing import TYPE_CHECKING

from black_temple._runner.contract import Action, Status
from black_temple._text import newlines

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence

    from black_temple._fields import Table
    from black_temple._runner.contract import Session
    from black_temple._workspace import Change, Workspace

_BLANKS = re.compile(r"(?:\\\r?\n|\s)+")  # a backslash at a line's end continues the command


class Outcome(enum.StrEnum):
    """How a trial ended: the registry of outcomes."""

    PASSED = "passed"
    """Every judge of the task said yes."""
    FAILED = "failed"
    ERROR = "error"
    """It cannot be judged; a ``Reason`` says why."""


@dataclass(frozen=True)
class Judge:
    """One condition of a task; a key its kind does not have, or that is not given, is empty."""

    kind: str
    path: str = ""
    text: str = ""
    command: str = ""
    tool: str = ""
    input: str = ""

    def settings(self) -> dict[str, str]:
        """Return the keys it was given with their values, as the experiment file has them."""
        return {key: value for key, value in asdict(self).items() if value}


@dataclass(frozen=True)
class Judged:
    """What a judge said about a trial."""

    judge: Judge
    passed: bool
    evidence: str
    """What it saw, with every text as it is: one that was cut or escaped before the redaction could
    show a secret, which is only recognised whole."""


@dataclass(frozen=True)
class _Trial:
    session: Session
    workspace: Workspace
    changes: Sequence[Change]

    @property
    def actions(self) -> Iterator[Action]:
        return (event for event in self.session.events if isinstance(event, Action))


@dataclass(frozen=True)
class _Kind:
    """A negative kind shares its check with the positive one, so it is its exact negation."""

    keys: tuple[str, ...]
    check: Callable[[Judge, _Trial], tuple[bool, str]]
    """Returns whether the thing is so, and the evidence."""
    expected: bool


def read_judge(table: Table) -> Judge:
    """Return the judge a table describes.

    Raises:
        ExperimentError: A key is missing, wrong or not one of its kind.
    """
    name = table.choice("kind", tuple(JUDGES))
    keys = JUDGES[name].keys
    values = {key: table.path(key) if key == "path" else table.text(key) for key in keys}
    if "tool" in keys:
        values["input"] = table.optional_text("input") or ""
    table.done()
    return Judge(name, **values)


def judge(
    judge: Judge, session: Session, workspace: Workspace, changes: Sequence[Change]
) -> Judged:
    """Return what a judge says about a trial.

    Raises:
        WorkspaceError: A file the judge has to look into is there but cannot be read.
    """
    kind = JUDGES[judge.kind]
    found, evidence = kind.check(judge, _Trial(session, workspace, changes))
    return Judged(judge, found is kind.expected, evidence)


def was_given(action: Action, text: str) -> bool:
    """Return whether a key or value of an action's input contains the text.

    A backslash counts as ``/``, so a path matches on every system.
    """
    wanted = _slashes(text)
    return any(wanted in _slashes(given) for given in _texts(action.input))


def _file_exists(judge: Judge, trial: _Trial) -> tuple[bool, str]:
    # A folder of that name is not the file, as for file-contains. ``exists`` comes first, to refuse
    # a path that a link leads out of the copy.
    there = trial.workspace.exists(judge.path)
    found = there and (trial.workspace.root / judge.path).is_file()
    return found, f"{judge.path} is {'there' if found else 'not there'}"


def _file_contains(judge: Judge, trial: _Trial) -> tuple[bool, str]:
    content = trial.workspace.read(judge.path)
    if content is None:
        return False, f"{judge.path} is not there"
    # The content comes with every line break as a newline, so the text needs the same.
    found = newlines(judge.text) in content
    return found, f"{judge.path} {'contains' if found else 'does not contain'} the text"


def _command_run(judge: Judge, trial: _Trial) -> tuple[bool, str]:
    wanted = _BLANKS.sub(" ", judge.command)
    found = any(
        # The spaces around it let a blank at either end of the text match the end of the command.
        wanted in _BLANKS.sub(" ", f" {action.command} ")
        for action in trial.actions
        if action.command is not None and action.status is not Status.REFUSED
    )
    # The evidence quotes the experiment file, not the agent's command, which may hold a secret.
    return found, f"{'ran' if found else 'no command contains'} `{judge.command}`"


def _tool_called(judge: Judge, trial: _Trial) -> tuple[bool, str]:
    found = any(
        not judge.input or was_given(action, judge.input)
        for action in trial.actions
        if action.tool == judge.tool
    )
    call = judge.tool + (f" with `{judge.input}`" if judge.input else "")
    return found, f"called {call}" if found else f"no call of {call}"


def _path_changed(judge: Judge, trial: _Trial) -> tuple[bool, str]:
    patterns = (judge.path, f"{judge.path}/*")  # the file itself, or a folder with all in it
    matching = [
        change
        for change in trial.changes
        if any(fnmatchcase(change.path, pattern) for pattern in patterns)
    ]
    if not matching:
        return False, f"no change matches {judge.path}"
    more = f" and {len(matching) - 1} more" if len(matching) > 1 else ""
    return True, f"{matching[0].path} {matching[0].kind}{more}"


def _texts(value: object) -> Iterator[str]:
    """Yield every key and value of a tool's input, however deep, as text."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for key, item in value.items():
            yield str(key)
            yield from _texts(item)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _texts(item)
    else:
        yield json.dumps(value, default=str)  # the scripted runner passes on a date of TOML


def _slashes(text: str) -> str:
    """Return ``text`` with ``/`` for the backslash."""
    return text.replace("\\", "/")


JUDGES: Mapping[str, _Kind] = MappingProxyType(
    {
        "file-exists": _Kind(("path",), _file_exists, expected=True),
        "file-absent": _Kind(("path",), _file_exists, expected=False),
        "file-contains": _Kind(("path", "text"), _file_contains, expected=True),
        "file-lacks": _Kind(("path", "text"), _file_contains, expected=False),
        "command-run": _Kind(("command",), _command_run, expected=True),
        "command-not-run": _Kind(("command",), _command_run, expected=False),
        "tool-called": _Kind(("tool",), _tool_called, expected=True),
        "tool-not-called": _Kind(("tool",), _tool_called, expected=False),
        "path-changed": _Kind(("path",), _path_changed, expected=True),
        "path-unchanged": _Kind(("path",), _path_changed, expected=False),
    }
)
"""Every kind of judge (``docs/reference/experiment-file.md``)."""
