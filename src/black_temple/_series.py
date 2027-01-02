"""A series of trials: what any run of them has, whichever trial comes next."""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from black_temple._attest import MANIFEST, Manifest
from black_temple._budget import Spending
from black_temple._judge import Outcome
from black_temple._output import RunDirectory
from black_temple._record import Filed, record, record_text
from black_temple._runner.contract import Reason
from black_temple._text import dollars
from black_temple._trial import run_trial
from black_temple._workspace import Snapshot

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from black_temple._config import ExperimentFile
    from black_temple._record import Trial
    from black_temple._runner.contract import Runner
    from black_temple._task import Task
    from black_temple._trial import Alteration, Ended

CORRECT_ERRORS = "Correct what the errors name."
"""What to do where trials that could not be judged left something open."""

_HARNESS_ERRORS = 3  # in a row, after which a series stops


@dataclass
class Series:
    """Trials of one frozen setup, within the budget of its experiment file."""

    experiment: ExperimentFile
    runner: Runner
    without: tuple[Path, ...] = field(default=(), kw_only=True)
    """Files that are no part of the setup, should they lie in it: the reports to be written."""
    trials: list[Trial] = field(default_factory=list, init=False)
    """The trials that have ended, in the order they ran."""
    filed: list[Filed] = field(default_factory=list, init=False)
    """The records of these trials in the same order; the last trial has none if it could not be
    written."""
    omitted: tuple[str, ...] = field(default=(), init=False)
    """The paths of the setup that no copy has, known once the setup is frozen."""
    setup_hash: str | None = field(default=None, init=False)
    """The hash of the frozen setup, as each record of an unchanged trial states it; None until it
    is frozen."""
    folder: Path | None = field(default=None, init=False)
    """Where the records are, once there is such a folder."""
    manifest_hash: str | None = field(default=None, init=False)
    """The SHA-256 of the manifest in that folder; None until something is recorded."""
    stopped: str | None = field(default=None, init=False)
    """Why it stopped before every planned trial had run, and what to do about it."""
    snapshot: Snapshot = field(init=False, repr=False)
    """The frozen setup; there from the call of ``ready`` to the end of ``opened``."""
    _spending: Spending = field(init=False, repr=False)
    _directory: RunDirectory = field(init=False, repr=False)
    _manifest: Manifest = field(init=False, repr=False)

    @contextlib.contextmanager
    def opened(self, ready: Callable[[], None] | None = None) -> Iterator[None]:
        """Freeze the setup and make the folder of the records; the frozen copy goes at the end.

        ``ready`` is called once, when the setup is frozen and nothing has been spent yet.

        Raises:
            WorkspaceError: A copy of the setup cannot be made or removed.
            OutputError: The folder cannot be made.
        """
        self._spending = Spending(self.experiment.budget)
        # The experiment file, the records and a report of earlier runs are no part of the setup:
        # with them the same setup would get another hash, and the agent could read how it is
        # judged.
        without = (self.experiment.path, self.experiment.records, *self.without)
        with Snapshot.take(self.experiment.root, without=without) as self.snapshot:
            self.omitted, self.setup_hash = self.snapshot.omitted, self.snapshot.digest
            if ready is not None:
                ready()
            self._directory = RunDirectory.create(self.experiment.records, datetime.now(UTC))
            self._manifest = Manifest()
            self.folder = self._directory.path
            yield

    @property
    def recorded(self) -> int:
        """How many trials have a record."""
        return len(self.filed)

    def may_go_on(self) -> bool:
        """Return whether another trial may start; if not, ``stopped`` says why."""
        self.stopped = self._useless() or self._spending.over()
        return self.stopped is None

    @property
    def stopped_by_errors(self) -> bool:
        """Whether it stopped because its trials could not be judged, not because of the budget."""
        return (
            self.stopped is not None
            and self._useless() is not None
            and self.trials[-1].reason is not Reason.BUDGET
        )

    @property
    def stopped_by_unknown_cost(self) -> bool:
        """Whether it stopped because a judged trial did not say what it cost, despite a limit."""
        return (
            self.stopped is not None
            and self.experiment.budget.cost is not None
            and any(trial.session.cost is None for trial in self.trials)
            and self._useless() is None
        )

    def try_task(
        self,
        task: Task,
        number: int,
        *,
        name: str,
        alteration: Alteration | None = None,
    ) -> Ended:
        """Run one trial, record it and count what it cost; ask ``may_go_on`` first.

        Args:
            task: What to try.
            number: The number of this trial of the task with this setup, from 1.
            name: The file name of its record.
            alteration: What makes the copy a variant; None for the unchanged setup.

        Raises:
            WorkspaceError: A copy of the setup cannot be made.
            OutputError: The record or the manifest cannot be written.
        """
        ended = run_trial(
            task,
            number,
            snapshot=self.snapshot,
            runner=self.runner,
            deadline=self._spending.deadline,
            cost=self._spending.cost_left(),
            alteration=alteration,
        )
        self.trials.append(ended.trial)  # first, because it counts even without a record
        text = record_text(record(ended.trial, ended.redactor))
        self._directory.write(name, text)
        place = f"{self._directory.path.name}/{name}"
        self.filed.append(Filed(ended.trial.outcome, place, self._manifest.add(name, text)))
        # After every record, so that a run which is interrupted has a manifest as well.
        self._directory.write(MANIFEST, self._manifest.text)
        self.manifest_hash = self._manifest.hash
        self._spending.add(ended.trial.session.cost)
        return ended

    def _useless(self) -> str | None:
        """Return why a further trial would be a waste, judging by the last ones."""
        if not self.trials:
            return None
        trial, limit = self.trials[-1], self.experiment.budget.cost
        if trial.reason is Reason.NOT_STARTED:
            return "the agent could not be started, and the next trial would fail the same way."
        if trial.reason is Reason.BUDGET:
            return "the budget ended the last trial. Raise it in the experiment file."
        last = [trial.reason for trial in self.trials[-_HARNESS_ERRORS:]]
        if last == [Reason.HARNESS_ERROR] * _HARNESS_ERRORS:
            return (
                f"the last {_HARNESS_ERRORS} trials all ended in a harness error. Correct it first."
            )
        # Not the limit is to blame: a trial without an error may well say what it cost.
        if limit is not None and trial.outcome is Outcome.ERROR and trial.session.cost is None:
            return (
                "the last trial ended in an error and did not say what it cost, so the limit of "
                f"{dollars(limit)} cannot be kept. Correct the error first."
            )
        return None
