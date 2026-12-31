"""The Claude Code runner: starts ``claude`` without a terminal and reads its event stream."""

from __future__ import annotations

import json
import math
import os
import re
import textwrap
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from black_temple._exec import ProgramError, minimal_environment, run_program
from black_temple._runner.contract import Action, Failure, Message, Reason, Session, Status
from black_temple._workspace import WorkspaceError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from black_temple._exec import Finished
    from black_temple._fields import Table
    from black_temple._runner.contract import Event, Request

_PROGRAM = "claude"
_PERMISSION_MODES = (
    "acceptEdits",
    "auto",
    "bypassPermissions",
    "default",
    "dontAsk",
    "manual",
    "plan",
)
_MODEL = re.compile(r"[A-Za-z0-9._:/\[\]@][A-Za-z0-9._:/\[\]@-]*")  # never read as an option
_VARIABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_CONNECTORS = ".mcp.json"
_SWITCHES = {
    # What belongs to the user, not to the setup under test, stays out of a trial.
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
    "ENABLE_CLAUDEAI_MCP_SERVERS": "false",
    # Every trial of a run uses the same version, and sends nothing but its requests to the model.
    "DISABLE_AUTOUPDATER": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    # Not CLAUDE_CODE_SUBPROCESS_ENV_SCRUB, which would keep credentials from the agent's commands:
    # with it Claude Code ignores the permission mode it is given and starts in the default one.
}
_SHELLS = frozenset({"Bash", "Monitor", "PowerShell"})
_MAX_DETAIL = 300  # characters


class ClaudeCodeRunner:
    """Drives Claude Code. Its settings name what it may do, the model and variables to pass on."""

    name = "claude-code"
    calls_model = True

    def __init__(self, table: Table) -> None:
        """Read the runner's settings.

        Raises:
            ExperimentError: A key is missing, wrong or not known, or a variable to pass on is not
                set. The message never holds what ``env`` says, which may be a secret put there by
                mistake.
        """
        self._mode = table.choice("permission-mode", _PERMISSION_MODES)
        self._model = table.optional_text("model")
        if self._model is not None and not _MODEL.fullmatch(self._model):
            problem = "must be a model's name: letters, digits and . _ : / [ ] @ -, no - first"
            error = table.error("model", problem)
            raise error
        self._variables = table.texts("env")
        table.done()
        for number, variable in enumerate(self._variables, start=1):
            if not _VARIABLE.fullmatch(variable):
                problem = "must be the name of an environment variable, never its value"
            elif variable not in os.environ:
                problem = "names an environment variable that is not set. Set it, or take it out"
            else:
                continue
            error = table.error(f"env[{number}]", problem)
            raise error

    @property
    def settings(self) -> Mapping[str, str]:
        """The permission mode, and the model where the file names one."""
        model = {} if self._model is None else {"model": self._model}
        return {"permission-mode": self._mode, **model}

    @property
    def secrets(self) -> tuple[str, ...]:
        """The names of the variables passed on."""
        return self._variables

    def run(self, request: Request) -> Session:
        """Run Claude Code once in the copy, and return what its event stream says."""
        try:
            done = run_program(
                self._command(request),
                cwd=request.workspace.root,
                env=minimal_environment(self._variables) | _SWITCHES,
                timeout=request.timeout,
                stdin=request.prompt,
            )
        except (ProgramError, WorkspaceError) as err:
            return Session(failure=Failure(Reason.NOT_STARTED, str(err)))
        stream = _read_stream(done.stdout)
        return Session(
            events=stream.events(),
            failure=_failure(done, stream, request.timeout) or self._other_mode(stream),
            version=_text(stream.init.get("claude_code_version")) or None,
            model=_text(stream.init.get("model")) or None,
            cost=_cost(stream.results),
        )

    def _command(self, request: Request) -> list[str]:
        # Only what the project itself sets up: neither the user's settings nor their connectors.
        command = [_PROGRAM, "-p", "--output-format", "stream-json", "--verbose"]
        command += ["--setting-sources", "project", "--strict-mcp-config"]
        if request.workspace.exists(_CONNECTORS):
            command += ["--mcp-config", _CONNECTORS]
        # Nobody is there to answer, so what would need an answer is refused.
        command += ["--permission-mode", self._mode, "--permission-prompts", "none"]
        command += ["--no-session-persistence"]
        if self._model is not None:
            command += ["--model", self._model]
        if request.cost is not None:
            command += ["--max-budget-usd", str(request.cost)]
        return command

    def _other_mode(self, stream: _Stream) -> Failure | None:
        # A setting or a variable can override the mode; the trial then measured something else.
        started = _text(stream.init.get("permissionMode"))
        asked = "default" if self._mode == "manual" else self._mode  # two names of one mode
        if started in {"", asked}:
            return None
        message = (
            f"Claude Code started in the permission mode {_bounded(started)}, not in {self._mode} "
            "as asked. Look for a managed setting, a setting of the project or a variable named in "
            "env that overrides it, or ask for another mode."
        )
        return Failure(Reason.HARNESS_ERROR, message)


@dataclass
class _Stream:
    """What the event stream says. The results of calls arrive in any order."""

    init: Mapping[str, object] = field(default_factory=dict)
    """The first one: a later turn may start in a mode the agent changed to."""
    results: list[Mapping[str, object]] = field(default_factory=list)
    """How each turn ended: a task in the background can start another turn after the first."""
    blocks: list[Mapping[str, object]] = field(default_factory=list)
    """The agent's texts and tool calls, in order."""
    answers: dict[str, Mapping[str, object]] = field(default_factory=dict)
    """The results of the calls, by the call's identifier."""
    refused: set[str] = field(default_factory=set)
    """The identifiers of the calls that were not allowed."""

    def events(self) -> tuple[Event, ...]:
        return tuple(
            self._action(block)
            if block.get("type") == "tool_use"
            else Message(_text(block.get("text")))
            for block in self.blocks
        )

    def _action(self, block: Mapping[str, object]) -> Action:
        call = _text(block.get("id"))
        tool = _text(block.get("name"))
        given = _mapping(block.get("input"))
        answer = self.answers.get(call)
        if call in self.refused:
            status = Status.REFUSED
        elif answer is None:
            status = Status.UNFINISHED
        else:
            status = Status.FAILED if answer.get("is_error") is True else Status.DONE
        return Action(
            tool=tool,
            input=given,
            status=status,
            result=_content((answer or {}).get("content")),
            command=_text(given.get("command")) if tool in _SHELLS else None,
        )


def _read_stream(output: str) -> _Stream:
    """Read the events, one JSON object a line; what is unknown or malformed is passed over."""
    stream = _Stream()
    for line in output.split("\n"):  # not splitlines: JSON may hold other line separators as is
        try:
            event = _mapping(json.loads(line))
        except (ValueError, RecursionError):
            continue
        blocks = map(_mapping, _list(_mapping(event.get("message")).get("content")))
        match event.get("type"), event.get("subtype"):
            case "system", "init":
                stream.init = stream.init or event
            case "result", _:
                stream.results.append(event)
                denials = map(_mapping, _list(event.get("permission_denials")))
                stream.refused |= {_text(denial.get("tool_use_id")) for denial in denials}
            case "assistant", _:
                stream.blocks += [b for b in blocks if b.get("type") in {"text", "tool_use"}]
            case "user", _:
                results = (block for block in blocks if block.get("type") == "tool_result")
                stream.answers |= {_text(block.get("tool_use_id")): block for block in results}
                # Says so at once, and may know of a hook's refusal that the last event leaves out.
                notes = map(_mapping, _list(event.get("tool_result_meta")))
                stream.refused |= {_text(note.get("id")) for note in notes if _rejected(note)}
    return stream


def _rejected(note: Mapping[str, object]) -> bool:
    return _mapping(note.get("permission_decision")).get("decision") == "reject"


def _failure(done: Finished, stream: _Stream, timeout: float) -> Failure | None:
    """Return why the session cannot be judged, if it cannot."""
    if done.timed_out:
        message = (
            f"Claude Code was stopped after {timeout:g} seconds. "
            "Give the task a longer timeout if it needs one."
        )
        return Failure(Reason.TIMEOUT, message)
    if done.truncated:
        message = "Claude Code printed more than can be kept. Give the task a smaller job."
        return Failure(Reason.UNREADABLE, message)
    if not stream.results:
        said = _bounded(done.stderr) or "It gave no reason; check that its version is supported."
        message = f"Claude Code ended with code {done.code} and without a result. {said}"
        return Failure(Reason.UNREADABLE, message)
    result = stream.results[-1]
    if _succeeded(result):
        return None
    subtype = _text(result.get("subtype"))
    kind = [] if subtype == "success" else [subtype]
    errors = [_text(error) for error in _list(result.get("errors"))]
    details = _bounded(" ".join([*kind, *errors, _text(result.get("result"))]))
    message = f"Claude Code reported an error: {details or 'it gave no reason'}"
    over_budget = subtype == "error_max_budget_usd"
    return Failure(Reason.BUDGET if over_budget else Reason.HARNESS_ERROR, message)


def _succeeded(result: Mapping[str, object]) -> bool:
    return result.get("subtype") == "success" and not result.get("is_error")


def _bounded(text: str) -> str:
    # Cut between words only: half a secret would escape the redaction of the record.
    return textwrap.shorten(
        text, _MAX_DETAIL, placeholder=" …", break_long_words=False, break_on_hyphens=False
    )


def _cost(results: list[Mapping[str, object]]) -> float | None:
    """Return the last total: each result repeats the ones before, but a crash may report zero."""
    costs = [_dollars(result.get("total_cost_usd")) for result in results]
    known = [cost for cost in costs if cost]
    if known:
        return known[-1]
    return costs[-1] if results and _succeeded(results[-1]) else None


def _dollars(cost: object) -> float | None:
    if isinstance(cost, bool) or not isinstance(cost, int | float):
        return None
    try:
        return float(cost) if math.isfinite(cost) and cost >= 0 else None
    except OverflowError:  # an integer beyond every float
        return None


def _content(value: object) -> str:
    """Return the text of a tool's result: a text, or a list of blocks of which some are text."""
    if isinstance(value, str):
        return value
    blocks = map(_mapping, _list(value))
    return "\n".join(_text(block.get("text")) for block in blocks if block.get("type") == "text")


def _mapping(value: object) -> Mapping[str, object]:
    return value if isinstance(value, dict) else {}


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""
