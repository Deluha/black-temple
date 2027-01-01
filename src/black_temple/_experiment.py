"""The experiment: the comparison of the unchanged setup with one variant of it, on one task."""

from __future__ import annotations

import dataclasses
import enum
import hashlib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from black_temple._judge import Outcome
from black_temple._record import Variant
from black_temple._series import Series
from black_temple._setup.discovery import read_text, real_path
from black_temple._stats import Side, Verdict
from black_temple._trial import Alteration
from black_temple._workspace import rewritten

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable

    from black_temple._mutate.contract import Operator, Target
    from black_temple._record import Trial
    from black_temple._stats import Decision
    from black_temple._task import Task
    from black_temple._trial import Ended
    from black_temple._workspace import Workspace


class Turn(enum.Enum):
    """Which setup the next trial of a comparison gets."""

    UNCHANGED = enum.auto()
    CHANGED = enum.auto()


def next_turn(unchanged: int, changed: int, cap: int) -> Turn | None:
    """Return whose turn it is after so many trials of each setup; None when both have ``cap``.

    The setup with fewer trials is next. Where both have the same number a new pair begins, and the
    two take turns at going first in it: the unchanged setup in the first pair, the changed one in
    the second.
    """
    if unchanged == changed:
        if changed >= cap:
            return None
        return Turn.CHANGED if changed % 2 else Turn.UNCHANGED
    return Turn.UNCHANGED if unchanged < changed else Turn.CHANGED


@dataclass
class Comparison:
    """One task with the unchanged setup and with one variant, and the trials of both so far."""

    number: int
    """Its place among the comparisons of the experiment, from 1."""
    task: Task
    operator: Operator
    target: Target
    alteration: Alteration = field(repr=False)
    setup_hash: str
    """The hash of the variant, as the record of each of its trials will state it."""
    unchanged: list[Trial] = field(default_factory=list, init=False)
    """The trials of the unchanged setup it has seen, errors included, in the order they ran."""
    changed: list[Trial] = field(default_factory=list, init=False)
    """The trials of the variant, likewise."""
    verdict: Verdict = field(default=Verdict.UNDECIDED, init=False)
    """What the trials say; the first verdict that is not *undecided* ends the comparison."""

    @property
    def sides(self) -> tuple[Side, Side]:
        """What counts of the unchanged and of the changed trials: those that could be judged."""
        return _side(self.unchanged), _side(self.changed)

    def cannot_be_judged(self, cap: int) -> bool:
        """Return whether a setup has all its trials and not one that could be judged."""
        return any(
            len(trials) >= cap and not _side(trials).trials
            for trials in (self.unchanged, self.changed)
        )


@dataclass
class Experiment(Series):
    """Comparisons on one frozen setup, one after another, within one budget."""

    cap: int
    """The most trials of one task with one setup."""
    comparisons: list[Comparison] = field(default_factory=list, init=False)
    """Those that were prepared, in that order."""

    def prepare(self, task: Task, operator: Operator, target: Target) -> Comparison | None:
        """Return the comparison of a task with and without one change, before any of its trials.

        Call it while the experiment is ``opened``; it spends nothing.

        Returns:
            The comparison; None when there is nothing to compare, because the operator does not
            apply to the target or no copy has the file.

        Raises:
            SetupError: The file cannot be read or is not UTF-8.
        """
        snapshot = self.snapshot
        place = real_path(snapshot.root, target.path)  # a link stays, and its file is changed
        if place not in snapshot.files:
            return None
        text = operator.apply(read_text(snapshot.root, target.path), target)
        if text is None:
            return None

        # Every copy has the same file, so the operator need not be asked again.
        def apply(workspace: Workspace) -> None:
            workspace.rewrite(target.path, lambda _: text)

        raw = rewritten(target.path, (snapshot.root / place).read_bytes(), lambda _: text)
        files = {**snapshot.files, place: hashlib.sha256(raw).hexdigest()}
        comparison = Comparison(
            number=len(self.comparisons) + 1,
            task=task,
            operator=operator,
            target=target,
            alteration=Alteration(Variant(operator.name, target.rules), apply),
            setup_hash=dataclasses.replace(snapshot, files=files).digest,
        )
        self.comparisons.append(comparison)
        return comparison

    def run(self, comparison: Comparison, decision: Decision) -> Generator[Ended, None, None]:
        """Run the trials of a comparison, and yield each once it has ended and is recorded.

        It starts from the unchanged trials that earlier comparisons of the task have left, and
        ``next_turn`` says which setup is next. It ends as soon as the ``decision`` settles it,
        which may be before its first trial.

        A trial that ends in an error counts for neither side, but it takes its turn and a place
        under the cap like any other. So a comparison that is not settled ends after at most ``cap``
        trials of each setup, whatever becomes of them, and earlier where one setup has used up its
        own without a single one that could be judged. It also ends when the budget does not allow
        the next trial: then ``stopped`` says why.

        Run one comparison at a time, while the experiment is ``opened``.

        Raises:
            WorkspaceError: A copy of the setup cannot be made.
            OutputError: A record cannot be written.
        """
        task, unchanged, changed = comparison.task, comparison.unchanged, comparison.changed
        unchanged[:] = [t for t in self.trials if t.variant is None and t.task.name == task.name]
        while True:
            comparison.verdict = decision.verdict(*comparison.sides)
            if comparison.verdict is not Verdict.UNDECIDED or comparison.cannot_be_judged(self.cap):
                return
            turn = next_turn(len(unchanged), len(changed), self.cap)
            if turn is None or not self.may_go_on():
                return
            if turn is Turn.UNCHANGED:
                number = len(unchanged) + 1
                ended = self.try_task(task, number, name=f"{task.name}-{number}.json")
                unchanged.append(ended.trial)
            else:
                number = len(changed) + 1
                # No task name has an underscore, so this is no other task's record. A dot would
                # not do: Windows takes con.1-1.json for the console.
                name = f"{task.name}_{comparison.number}-{number}.json"
                ended = self.try_task(task, number, name=name, alteration=comparison.alteration)
                changed.append(ended.trial)
            yield ended


def _side(trials: Iterable[Trial]) -> Side:
    judged = [trial.outcome for trial in trials if trial.outcome is not Outcome.ERROR]
    return Side(judged.count(Outcome.PASSED), len(judged))
