"""The experiment: the comparison of the unchanged setup with one variant of it, on one task."""

from __future__ import annotations

import dataclasses
import enum
import hashlib
from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from black_temple._cache import Earlier, Tried, earlier_trials
from black_temple._judge import Outcome
from black_temple._record import Variant, runner_fields
from black_temple._redact import Redactor
from black_temple._runner.contract import Reason
from black_temple._series import Series
from black_temple._setup.discovery import read_text, real_path
from black_temple._stats import Side, Verdict
from black_temple._trial import Alteration
from black_temple._workspace import rewritten

if TYPE_CHECKING:
    from collections.abc import Generator, Iterable, Iterator

    from black_temple._mutate.contract import Operator, Target
    from black_temple._record import Filed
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


def cannot_be_judged(sides: Iterable[tuple[int, int]], cap: int) -> bool:
    """Return whether a setup has all its trials and each ended in an error.

    Args:
        sides: For each setup its number of trials, and of those with an error.
        cap: How many trials are all.
    """
    return any(ended >= cap and errors == ended for ended, errors in sides)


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
    unchanged: list[Filed] = field(default_factory=list, init=False)
    """How the trials of the unchanged setup it has seen ended: those of earlier runs that count
    again, then those of this run, errors included."""
    changed: list[Filed] = field(default_factory=list, init=False)
    """How the trials of the variant ended, likewise."""
    verdict: Verdict = field(default=Verdict.UNDECIDED, init=False)
    """What the trials say; the first verdict that is not *undecided* ends the comparison."""
    cut: Turn | None = field(default=None, init=False)
    """The setup with a trial that the budget cut short; at most one, because no trial follows it.
    It counts for neither side, but says nothing against the setup, the task or the harness."""

    @property
    def sides(self) -> tuple[Side, Side]:
        """What counts of the unchanged and of the changed trials: those that could be judged."""
        return side(t.outcome for t in self.unchanged), side(t.outcome for t in self.changed)

    def cannot_be_judged(self, cap: int) -> bool:
        """Return whether a setup has all its trials and each ended in an error of its own."""
        return cannot_be_judged(self._errors(), cap)

    def left_open_by_errors(self, cap: int) -> bool:
        """Return whether it is undecided because too few of its trials could be judged.

        That is so where a setup ``cannot_be_judged``, or where both have all their trials and at
        least half of those of one ended in an error of their own: then it would be so whatever the
        trial that the budget ``cut`` had come to.
        """
        if self.verdict is not Verdict.UNDECIDED:
            return False
        sides = tuple(self._errors())
        return self.cannot_be_judged(cap) or (
            all(ended >= cap for ended, _ in sides)
            and any(2 * errors >= ended for ended, errors in sides)
        )

    def _errors(self) -> Iterator[tuple[int, int]]:
        """Yield for each setup its number of trials, and of those with an error of their own."""
        for turn, trials in ((Turn.UNCHANGED, self.unchanged), (Turn.CHANGED, self.changed)):
            errors = sum(trial.outcome is Outcome.ERROR for trial in trials)
            yield len(trials), errors - (self.cut is turn)


@dataclass
class Experiment(Series):
    """Comparisons on one frozen setup, one after another, within one budget."""

    cap: int
    """The most trials of one task with one setup."""
    comparisons: list[Comparison] = field(default_factory=list, init=False)
    """Those that were prepared, in that order."""
    outdated: bool = field(default=False, init=False)
    """Whether a trial of this run reported another model or version than the earlier trials had.
    Since then these are forgotten, and each comparison has only the trials of this run and the
    verdict they give: run them all once more, from the first. That can happen only once."""
    _earlier: Earlier = field(default_factory=Earlier, init=False, repr=False)
    _replayed: Counter[Tried] = field(default_factory=Counter, init=False, repr=False)

    @property
    def replayed(self) -> int:
        """How many trials of earlier runs have counted; one that comparisons share counts once."""
        return self._replayed.total()

    @property
    def skipped(self) -> int:
        """How many files among the earlier records could not be read or relied on."""
        return self._earlier.skipped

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
            alteration=Alteration(apply, Variant(operator.name, target.rules)),
            setup_hash=dataclasses.replace(snapshot, files=files).digest,
        )
        self.comparisons.append(comparison)
        return comparison

    def use_earlier_trials(self) -> None:
        """Let the trials of earlier runs count again, as far as nothing they depend on changed.

        Call it once, after the last ``prepare`` and before the first ``run``. Without it only the
        trials of this run count.
        """
        tried = {key for comparison in self.comparisons for key in self._tried(comparison).values()}
        # Any copy will do for the redactor: no experiment file can name one.
        redactor = Redactor(self.runner.secrets, self.snapshot.root)
        self._earlier = earlier_trials(self.experiment.records, tried, self.runner, redactor)

    def run(self, comparison: Comparison, decision: Decision) -> Generator[Ended, None, None]:
        """Run the trials of a comparison, and yield each once it has ended and is recorded.

        It starts from the unchanged trials that earlier comparisons of the task have left, and
        ``next_turn`` says which setup is next. That setup gets the next trial of an earlier run,
        which costs nothing and is not yielded; only when none is left a new one is run. It ends as
        soon as the ``decision`` settles it, which may be before its first trial.

        A trial that ends in an error counts for neither side, but it takes its turn and a place
        under the cap like any other. So a comparison that is not settled ends after at most ``cap``
        trials of each setup, whatever becomes of them, and earlier where one setup has used up its
        own and each ended in an error that is not the budget's. It also ends when the budget does
        not allow the next trial: then ``stopped`` says why. And it ends with the trial that makes
        the earlier ones ``outdated``, with the verdict that the trials of this run give.

        Run one comparison at a time, while the experiment is ``opened``.

        Raises:
            WorkspaceError: A copy of the setup cannot be made.
            OutputError: A record or the manifest cannot be written.
        """
        tried = self._tried(comparison)
        trials = {Turn.UNCHANGED: comparison.unchanged, Turn.CHANGED: comparison.changed}
        pool = tried[Turn.UNCHANGED]
        seen = self._earlier.trials.get(pool, ())[: self._replayed[pool]]
        comparison.unchanged[:] = [*seen, *self._own(comparison.task, None)]
        while True:
            comparison.cut = self._cut(comparison)
            comparison.verdict = decision.verdict(*comparison.sides)
            if comparison.verdict is not Verdict.UNDECIDED or comparison.cannot_be_judged(self.cap):
                return
            turn = next_turn(len(comparison.unchanged), len(comparison.changed), self.cap)
            if turn is None:
                return
            if earlier := self._replay(tried[turn]):
                trials[turn].append(earlier)
                continue
            if not self.may_go_on():
                return
            ended = self._try(comparison, turn, tried[turn])
            trials[turn].append(self.filed[-1])
            if forget := self._is_other_agent(ended):
                self._forget(decision)
            yield ended
            if forget:
                return

    def _tried(self, comparison: Comparison) -> dict[Turn, Tried]:
        task, operator = comparison.task, comparison.operator.name
        return {
            Turn.UNCHANGED: Tried(task, self.snapshot.digest, None),
            Turn.CHANGED: Tried(task, comparison.setup_hash, operator),
        }

    def _own(self, task: Task, variant: Variant | None) -> list[Filed]:
        """Return how the trials of this run with one task and setup ended."""
        return [
            filed
            for trial, filed in zip(self.trials, self.filed, strict=False)
            if trial.task.name == task.name and trial.variant == variant
        ]

    def _cut(self, comparison: Comparison) -> Turn | None:
        """Return which setup of a comparison has the trial that the budget cut short, if any.

        Only the last trial can be that one, and no trial of an earlier run: none ended in an error.
        """
        if not self.trials or self.trials[-1].reason is not Reason.BUDGET:
            return None
        trial = self.trials[-1]
        if trial.task.name != comparison.task.name:
            return None
        if trial.variant is None:
            return Turn.UNCHANGED
        return Turn.CHANGED if trial.variant == comparison.alteration.variant else None

    def _replay(self, tried: Tried) -> Filed | None:
        """Return how the next trial of an earlier run ended, None when no other is left."""
        earlier = self._earlier.trials.get(tried, ())
        if self.outdated or self._replayed[tried] >= len(earlier):
            return None
        self._replayed[tried] += 1
        return earlier[self._replayed[tried] - 1]

    def _try(self, comparison: Comparison, turn: Turn, tried: Tried) -> Ended:
        task = comparison.task
        alteration = comparison.alteration if turn is Turn.CHANGED else None
        own = self._own(task, alteration.variant if alteration else None)
        # Forgotten trials count here as well, so that no number comes twice.
        number = len(self._earlier.trials.get(tried, ())) + len(own) + 1
        # No task name has an underscore, so this is no other task's record. A dot would not do:
        # Windows takes con.1-1.json for the console.
        name = f"{task.name}_{comparison.number}" if alteration else task.name
        return self.try_task(task, number, name=f"{name}-{number}.json", alteration=alteration)

    def _is_other_agent(self, ended: Ended) -> bool:
        """Return whether a trial shows that the earlier ones had another model or version."""
        trial = ended.trial
        if self.outdated:
            return False
        runner = runner_fields(trial.runner, trial.settings, trial.session, ended.redactor)
        return not self._earlier.fit(runner, error=trial.outcome is Outcome.ERROR)

    def _forget(self, decision: Decision) -> None:
        """Take the earlier trials out of every comparison, and judge it by those of this run."""
        self.outdated = True
        self._replayed.clear()
        for comparison in self.comparisons:
            comparison.unchanged[:] = self._own(comparison.task, None)
            comparison.changed[:] = self._own(comparison.task, comparison.alteration.variant)
            comparison.cut = self._cut(comparison)
            comparison.verdict = decision.verdict(*comparison.sides)


def side(outcomes: Iterable[Outcome]) -> Side:
    """Return what counts of the trials of one setup that ended so: an error says nothing."""
    judged = [outcome for outcome in outcomes if outcome is not Outcome.ERROR]
    return Side(judged.count(Outcome.PASSED), len(judged))
