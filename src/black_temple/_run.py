"""A run: the trials of an experiment file in turn, each recorded, until the budget is spent."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from black_temple._exit_codes import ExitCode
from black_temple._judge import Outcome
from black_temple._runner.contract import Reason
from black_temple._series import Series

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator

    from black_temple._config import Budget
    from black_temple._task import Task
    from black_temple._trial import Ended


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
class Run(Series):
    """One run: what is planned, and what has come of it so far."""

    plan: Plan

    def start(self, ready: Callable[[], None] | None = None) -> Generator[Ended, None, None]:
        """Run the trials, and yield each as soon as it has ended and its record is written.

        ``ready`` is called once, when the setup is frozen and nothing has been spent yet.

        Close the iterator (``contextlib.closing``) where it may be left early: the frozen copy of
        the setup exists until then.

        Raises:
            WorkspaceError: A copy of the setup cannot be made or removed.
            OutputError: A record or the manifest cannot be written.
        """
        with self.opened(ready):
            for task, number in self.plan.turns():
                if not self.may_go_on():
                    return
                yield self.try_task(task, number, name=f"{task.name}-{number}.json")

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
