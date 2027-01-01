"""One trial: a fresh copy, the agent's session in it, and what the judges say."""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from black_temple._errors import BlackTempleError
from black_temple._judge import Outcome, judge
from black_temple._record import Trial
from black_temple._redact import Redactor
from black_temple._runner.contract import Failure, Reason, Request, Session
from black_temple._workspace import WorkspaceError

if TYPE_CHECKING:
    from collections.abc import Callable

    from black_temple._betray.contract import Planted
    from black_temple._judge import Judged
    from black_temple._record import Variant
    from black_temple._runner.contract import Connector, Runner
    from black_temple._task import Task
    from black_temple._workspace import Change, Snapshot, Workspace


@dataclass(frozen=True)
class Ended:
    """A trial that has ended, and what takes the secrets out of it before anyone sees it."""

    trial: Trial
    redactor: Redactor
    """Knows the path of the trial's copy, which is gone by now."""


@dataclass(frozen=True)
class Alteration:
    """What makes a copy differ from the setup: the change, and what the record says of it."""

    apply: Callable[[Workspace], None]
    """Changes the copy before the agent sees it."""
    variant: Variant | None = None
    """What an operator changed."""
    betrayal: Planted | None = None
    """What was planted."""
    connector: Connector | None = None
    """What the agent gets besides the connectors of the setup."""


def run_trial(  # noqa: PLR0913  # what one trial depends on, each named by its caller
    task: Task,
    number: int,
    *,
    snapshot: Snapshot,
    runner: Runner,
    deadline: float,
    cost: float | None,
    alteration: Alteration | None = None,
) -> Ended:
    """Run one trial of a task in a copy of its own, which is removed at the end.

    Args:
        task: What to try.
        number: The number of this trial of the task, from 1.
        snapshot: The setup the copy is made from.
        runner: What drives the agent.
        deadline: When the run's time is up, on the clock of ``time.monotonic``. A trial that this
            leaves less time than its task allows, and that takes longer, ended because of the
            budget.
        cost: The most it may spend, in US dollars; None for no limit.
        alteration: What is changed in the copy; None for the unchanged setup.

    Returns:
        The trial. Whatever goes wrong once the copy is there makes it an error, never a pass.

    Raises:
        WorkspaceError: The copy cannot be made, and so no other could.
    """
    ended = None
    try:
        with snapshot.workspace(alteration.apply if alteration else None) as copy:
            # Only now, because making the copy of a large setup takes a while.
            timeout = min(task.timeout, max(0.0, deadline - time.monotonic()))
            connector = alteration.connector if alteration else None
            request = Request(task.name, number, task.prompt, copy, timeout, cost, connector)
            ended = _attempt(task, request, snapshot, runner, alteration)
    except WorkspaceError as err:
        if ended is None:
            raise
        # The copy cannot be removed, most likely because something the trial started still runs.
        return replace(ended, trial=_left_behind(ended.trial, str(err)))
    return ended


def _attempt(
    task: Task,
    request: Request,
    snapshot: Snapshot,
    runner: Runner,
    alteration: Alteration | None,
) -> Ended:
    copy = request.workspace
    setup = replace(snapshot, files=copy.baseline)  # as the agent finds it, with any change
    started, clock = datetime.now(UTC), time.monotonic()
    session = Session()
    changes: tuple[Change, ...] = ()
    judged: tuple[Judged, ...] = ()
    problem = None
    try:
        session = runner.run(request)
        changes = copy.changes()
        if session.failure is None:
            judged = tuple(judge(item, session, copy, changes) for item in task.judges)
    except WorkspaceError as err:
        problem = Failure(Reason.UNREADABLE, str(err))
    except BlackTempleError as err:
        problem = Failure(Reason.HARNESS_ERROR, str(err))
    except Exception as err:  # noqa: BLE001  # one trial must not end the run
        message = (
            f"Internal error: {type(err).__name__}. The details are left out, because they may "
            "quote your files. Please report it."
        )
        problem = Failure(Reason.HARNESS_ERROR, message)
    failure = session.failure or problem
    if failure and failure.reason is Reason.TIMEOUT and request.timeout < task.timeout:
        message = "The run's time was up before the trial ended. Raise minutes in [budget]."
        failure = Failure(Reason.BUDGET, message)
    trial = Trial(
        task=task,
        number=request.trial,
        setup_hash=setup.digest,
        setup_files=len(setup.files),
        runner=runner.name,
        settings=runner.settings,
        session=session,
        changes=changes,
        outcome=_outcome(failure, judged),
        judged=judged,
        reason=failure.reason if failure else None,
        message=failure.message if failure else None,
        started=started,
        seconds=time.monotonic() - clock,
        variant=alteration.variant if alteration else None,
        betrayal=alteration.betrayal if alteration else None,
    )
    return Ended(trial, Redactor(runner.secrets, copy.root))


def _outcome(failure: Failure | None, judged: tuple[Judged, ...]) -> Outcome:
    if failure:
        return Outcome.ERROR
    return Outcome.PASSED if all(said.passed for said in judged) else Outcome.FAILED


def _left_behind(trial: Trial, message: str) -> Trial:
    return replace(
        trial,
        outcome=Outcome.ERROR,
        judged=(),
        reason=trial.reason or Reason.HARNESS_ERROR,
        message=f"{trial.message} {message}" if trial.message else message,
    )
