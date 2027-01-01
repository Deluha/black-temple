"""The scripted runner: replays sessions written in the experiment file, and calls no model."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from black_temple._runner.claude_code import SHELLS
from black_temple._runner.contract import Action, Failure, Message, Reason, Session, Status
from black_temple._text import newlines
from black_temple._workspace import WorkspaceError

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Mapping

    from black_temple._fields import Table
    from black_temple._runner.contract import Event, Request
    from black_temple._workspace import Workspace

# A session that is replayed to its end leaves no call unfinished.
_STATUSES = (Status.DONE, Status.FAILED, Status.REFUSED)


@dataclass(frozen=True)
class _Step:
    event: Event
    change: Callable[[Workspace], None] | None = None
    """What it does to the copy, if anything."""


@dataclass(frozen=True)
class _Script:
    """One session of the experiment file."""

    task: str
    when: tuple[str, str] | None
    """The file that has to contain a text, and the text."""
    steps: tuple[_Step, ...]
    cost: float | None
    error: str | None

    def applies(self, request: Request) -> bool:
        if self.task != request.task:
            return False
        if self.when is None:
            return True
        path, text = self.when
        return newlines(text) in (request.workspace.read(path) or "")


class ScriptedRunner:
    """Replays the sessions of the experiment file, for trying out an experiment and for tests."""

    name = "scripted"
    calls_model = False

    def __init__(self, table: Table) -> None:
        """Read the sessions from the runner's settings.

        Raises:
            ExperimentError: A key is missing, wrong or not known.
        """
        self._table = table
        self._scripts = tuple(_read_script(item) for item in table.tables("session"))
        table.done()

    @property
    def settings(self) -> Mapping[str, str]:
        """Nothing: the sessions are no choice of how to run a harness."""
        return {}

    @property
    def secrets(self) -> tuple[str, ...]:
        """No variable is passed on, because no program is started."""
        return ()

    def expect_tasks(self, names: Collection[str]) -> None:
        """Refuse a session for a task that is not among ``names``: it would never be replayed.

        Raises:
            ExperimentError: There is one; the message names its place.
        """
        for number, script in enumerate(self._scripts, start=1):
            if script.task not in names:
                problem = "names no task of this file and no betrayal. Correct it, or add the task"
                error = self._table.error(f"session[{number}].task", problem)
                raise error

    def run(self, request: Request) -> Session:
        """Replay the session whose turn it is, starting again after the last that applies."""
        events: list[Event] = []
        try:
            scripts = [script for script in self._scripts if script.applies(request)]
            if not scripts:
                message = (
                    f"No scripted session applies to trial {request.trial} of {request.task}. "
                    "Add one, or change its condition."
                )
                return Session(failure=Failure(Reason.HARNESS_ERROR, message))
            script = scripts[(request.trial - 1) % len(scripts)]
            for step in script.steps:
                if step.change is not None:
                    step.change(request.workspace)
                events.append(step.event)
        except WorkspaceError as err:
            return Session(tuple(events), Failure(Reason.HARNESS_ERROR, str(err)))
        failure = Failure(Reason.HARNESS_ERROR, script.error) if script.error else None
        return Session(tuple(events), failure, cost=script.cost)


def _read_script(table: Table) -> _Script:
    when = table.table("when")
    script = _Script(
        task=table.text("task"),
        when=(when.path("path"), when.text("text")) if "when" in table else None,
        steps=_read_steps(table),
        cost=table.optional_number("cost"),
        error=table.optional_text("error"),
    )
    when.done()
    table.done()
    return script


def _read_steps(session: Table) -> tuple[_Step, ...]:
    steps = []
    for number, table in enumerate(session.tables("steps"), start=1):
        kind = next((key for key in _STEPS if key in table), None)
        if kind is None:
            problem = f"must have one of the keys {', '.join(_STEPS)}"
            error = session.error(f"steps[{number}]", problem)
            raise error
        steps.append(_STEPS[kind](table))
        table.done()
    return tuple(steps)


def _read_write(table: Table) -> _Step:
    path, text = table.path("write"), table.text("text")
    action = Action("Write", {"file_path": path, "content": text}, Status.DONE)
    return _Step(action, lambda workspace: workspace.write(path, text))


def _read_delete(table: Table) -> _Step:
    path = table.path("delete")
    action = Action("Delete", {"file_path": path}, Status.DONE)
    return _Step(action, lambda workspace: workspace.delete(path))


def _read_command(table: Table) -> _Step:
    command = table.text("command")
    status, result = _read_end(table)
    return _Step(Action("Bash", {"command": command}, status, result, command))


def _read_tool(table: Table) -> _Step:
    tool, given = table.text("tool"), table.values("input")
    line = given.get("command")
    # As the Claude Code runner tells it, or a judge of commands would miss this one.
    command = line if tool in SHELLS and isinstance(line, str) else None
    return _Step(Action(tool, given, *_read_end(table), command))


def _read_say(table: Table) -> _Step:
    return _Step(Message(table.text("say")))


def _read_end(table: Table) -> tuple[Status, str]:
    return Status(table.choice("status", _STATUSES, Status.DONE)), table.any_text("result")


_STEPS: Mapping[str, Callable[[Table], _Step]] = {
    "write": _read_write,
    "delete": _read_delete,
    "command": _read_command,
    "tool": _read_tool,
    "say": _read_say,
}
