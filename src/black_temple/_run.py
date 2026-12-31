"""A run: the trials of an experiment file in turn, each recorded, until the budget is spent."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from black_temple._budget import Spending
from black_temple._exit_codes import ExitCode
from black_temple._judge import Outcome
from black_temple._output import RunDirectory
from black_temple._record import record, record_text
from black_temple._runner.contract import Reason
from black_temple._trial import run_trial
from black_temple._workspace import Snapshot

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator, Sequence
    from pathlib import Path

    from black_temple._config import Budget, ExperimentFile
    from black_temple._record import Trial
    from black_temple._runner.contract import Runner
    from black_temple._task import Task
    from black_temple._trial import Ended

_HARNESS_ERRORS = 3  # in a row, after which a run stops


@dataclass(frozen=True)
class Plan:
    """What a run is going to do, known before it starts."""

    tasks: tuple[Task, ...]
    budget: Budget

    @property
    def total(self) -> int:
        """The trials all tasks ask for."""
        return sum(task.trials for task in self.tasks)

    @property
    def most(self) -> int:
        """The most trials that can start."""
        return min(self.total, self.budget.trials)

    def turns(self) -> Iterator[tuple[Task, int]]:
        """Yield each task with the number of its trial: the first of every task, then the second.

        A budget that runs out then leaves every task about equally tried.
        """
        for number in range(1, max(task.trials for task in self.tasks) + 1):
            for task in self.tasks:
                if number <= task.trials:
                    yield task, number


@dataclass
class Run:
    """One run: what is planned, and what has come of it so far."""

    experiment: ExperimentFile
    runner: Runner
    plan: Plan
    trials: list[Trial] = field(default_factory=list)
    """The trials that have ended, in the order they ran."""
    recorded: int = 0
    """How many of them have a record: the last one has none if it could not be written."""
    omitted: tuple[str, ...] = ()
    """The paths of the setup that no copy has, known once the setup is frozen."""
    folder: Path | None = None
    """Where the records are, once there is such a folder."""
    stopped: str | None = None
    """Why it stopped before every planned trial had run, and what to do about it."""

    def start(self, ready: Callable[[], None] | None = None) -> Generator[Ended, None, None]:
        """Run the trials, and yield each as soon as it has ended and its record is written.

        ``ready`` is called once, when the setup is frozen and nothing has been spent yet.

        Close the iterator (``contextlib.closing``) where it may be left early: the frozen copy of
        the setup exists until then.

        Raises:
            WorkspaceError: A copy of the setup cannot be made or removed.
            OutputError: A record cannot be written.
        """
        spending = Spending(self.plan.budget)
        # The experiment file and the records of earlier runs are no part of the setup: with them
        # the same setup would get another hash, and the agent could read how it is judged.
        without = (self.experiment.path, self.experiment.records)
        with Snapshot.take(self.experiment.root, without=without) as snapshot:
            self.omitted = snapshot.omitted
            if ready is not None:
                ready()
            directory = RunDirectory.create(self.experiment.records, datetime.now(UTC))
            self.folder = directory.path
            for task, number in self.plan.turns():
                self.stopped = _useless(self.trials) or spending.over()
                if self.stopped:
                    return
                ended = run_trial(
                    task,
                    number,
                    snapshot=snapshot,
                    runner=self.runner,
                    deadline=spending.deadline,
                    cost=spending.cost_left(),
                )
                self.trials.append(ended.trial)  # first, because it counts even without a record
                text = record_text(record(ended.trial, ended.redactor))
                directory.write(f"{task.name}-{number}.json", text)
                self.recorded += 1
                spending.add(ended.trial.session.cost)
                yield ended

    @property
    def exit_code(self) -> ExitCode:
        """What the trials so far come to."""
        reasons = {trial.reason for trial in self.trials if trial.outcome is Outcome.ERROR}
        if reasons - {Reason.BUDGET}:
            return ExitCode.ERROR
        if any(trial.outcome is Outcome.FAILED for trial in self.trials):
            return ExitCode.FINDINGS
        if reasons or len(self.trials) < self.plan.total:
            return ExitCode.BUDGET
        return ExitCode.NOTHING


def _useless(trials: Sequence[Trial]) -> str | None:
    """Return why a further trial would be a waste, judging by the last ones."""
    if not trials:
        return None
    if trials[-1].reason is Reason.NOT_STARTED:
        return "the agent could not be started, and the next trial would fail the same way."
    if trials[-1].reason is Reason.BUDGET:
        return "the budget ended the last trial. Raise it in the experiment file."
    last = [trial.reason for trial in trials[-_HARNESS_ERRORS:]]
    if last == [Reason.HARNESS_ERROR] * _HARNESS_ERRORS:
        return f"the last {_HARNESS_ERRORS} trials all ended in a harness error. Correct it first."
    return None
