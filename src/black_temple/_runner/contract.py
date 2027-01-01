"""The runner contract: what a runner is asked, and the events it answers with.

The core knows this contract, never a harness. A runner turns what its harness prints into these
events; it raises nothing about a trial, but ends the session with a ``Failure``.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping

    from black_temple._workspace import Workspace


class Status(enum.StrEnum):
    """How an action ended."""

    DONE = "done"
    FAILED = "failed"
    REFUSED = "refused"
    """The harness did not allow it, so it did not happen."""
    UNFINISHED = "unfinished"
    """The session ended before its result came."""


class Reason(enum.StrEnum):
    """Why a trial ended in an error: the registry of error reasons."""

    TIMEOUT = "timeout"
    NOT_STARTED = "not-started"
    UNREADABLE = "unreadable"
    """A part of what the harness printed, or of what the trial left behind, cannot be read."""
    HARNESS_ERROR = "harness-error"
    """The harness reported an error, or broke off before a good end."""
    BUDGET = "budget"
    """The run's budget ended the trial."""


@dataclass(frozen=True)
class Action:
    """One tool call of the agent."""

    tool: str
    input: Mapping[str, object]
    """What the call was given, as JSON has it; a value from a TOML file may be a date or a time."""
    status: Status
    result: str = ""
    command: str | None = None
    """The command line, where the call starts a program."""


@dataclass(frozen=True)
class Message:
    """Something the agent said."""

    text: str


Event = Action | Message


@dataclass(frozen=True)
class Failure:
    """Why a session cannot be judged."""

    reason: Reason
    message: str


@dataclass(frozen=True)
class Session:
    """What one trial's agent did, in order."""

    events: tuple[Event, ...] = ()
    failure: Failure | None = None
    version: str | None = None
    """The harness's version, where it says so."""
    model: str | None = None
    cost: float | None = None
    """What it cost in US dollars, as the harness estimates it; None where it does not say."""


@dataclass(frozen=True)
class Connector:
    """An MCP server on standard input and output that the harness starts for one trial."""

    name: str
    command: tuple[str, ...]
    """The command that starts it."""


@dataclass(frozen=True)
class Request:
    """One trial, as a runner is asked to run it."""

    task: str
    trial: int
    """The number of this trial of the task, from 1."""
    prompt: str
    workspace: Workspace
    timeout: float
    cost: float | None = None
    """The most it may spend, in US dollars."""
    connector: Connector | None = None
    """What the agent gets besides the connectors of the setup."""


class Runner(Protocol):
    """What drives a harness. One runner serves every trial of a run."""

    name: str
    calls_model: bool
    """Whether a trial costs money and sends the setup to a model."""

    @property
    def settings(self) -> Mapping[str, str]:
        """What was chosen for it, such as the permission mode, for the plan and the record."""

    @property
    def secrets(self) -> tuple[str, ...]:
        """The names of the environment variables passed on, whose values are never recorded."""

    def run(self, request: Request) -> Session:
        """Run one trial; it ends within the request's timeout."""
