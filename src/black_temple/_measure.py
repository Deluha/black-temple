"""A measurement: which rules the tasks show to have an effect, and which they do not."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from black_temple._errors import ExperimentError
from black_temple._exit_codes import ExitCode
from black_temple._experiment import Experiment, side
from black_temple._findings import shorten
from black_temple._mutate.registry import OPERATORS
from black_temple._redact import Secrets
from black_temple._scope import matching, scope
from black_temple._setup.discovery import read_text
from black_temple._setup.model import load_setup
from black_temple._stats import Decision, Verdict
from black_temple._text import count, printable

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterable, Iterator, Mapping, Sequence

    from black_temple._config import Budget, ExperimentFile
    from black_temple._experiment import Comparison
    from black_temple._judge import Outcome
    from black_temple._mutate.contract import Operator, Target
    from black_temple._scope import Scope
    from black_temple._setup.model import Setup
    from black_temple._setup.rules import Rule
    from black_temple._since import Since
    from black_temple._task import Task
    from black_temple._trial import Ended

UNEXERCISED = "unexercised"
"""The kind of finding for rules that no task of the experiment file can exercise."""

KINDS: tuple[str, ...] = (Verdict.INERT, Verdict.LOAD_BEARING, Verdict.UNDECIDED, UNEXERCISED)
"""Every kind of finding of a measurement, in the order a report lists them."""

NO_EFFECT = "Inert means that no effect was found on these tasks, never that a rule is useless."
"""What to say wherever something is inert."""
ONLY_TOGETHER = "they matter only together or with their heading, so remove at most one."
"""What it means, and asks for, that a section is load-bearing and each of its rules alone inert."""
PICKED_LATER = (
    "Rules or tasks picked after seeing earlier findings are judged less strictly than error says; "
    "--fresh measures them anew."
)
"""What to say where a flag left out rules or tasks and trials of earlier runs may count."""


@dataclass(frozen=True)
class Item:
    """One change to the setup, and the tasks that could show its effect."""

    operator: Operator
    target: Target
    tasks: tuple[Task, ...]
    parts: tuple[Item, ...] = ()
    """Each of its rules alone, to be tried only when all of them together are load-bearing."""


@dataclass(frozen=True)
class Plan:
    """What a measurement is going to do, known before it starts."""

    tasks: tuple[Task, ...]
    items: tuple[Item, ...]
    """In the order of the setup."""
    idle: Mapping[str, str]
    """Why a task has nothing to measure, by its name; only tasks that have nothing."""
    unexercised: Mapping[str, int]
    """How many rules of a file no task of the experiment file can exercise, by its path."""
    unsuited: Mapping[str, int]
    """How many rules of a file the operator has nothing to change in, by its path."""
    cap: int
    """The most trials of one task with one setup."""
    budget: Budget
    rules: int
    """How many rules the setup has."""
    unaffected: int
    """How many of them are left out because they are as they were at the revision."""
    narrowed: bool
    """Whether tasks or rules are left out, for that reason or because others were named."""
    since: Since | None
    """What the setup was compared with, if only what a change affects is to be measured."""

    def comparisons(self, task: Task) -> tuple[int, int]:
        """Return how many comparisons a task has at once, and how many more may follow."""
        items = [item for item in self.items if task in item.tasks]
        return len(items), sum(len(item.parts) for item in items)

    @property
    def total(self) -> int:
        """The most trials it can take, when nothing is settled before the cap."""
        # The comparisons of a task share its unchanged trials.
        numbers = [sum(self.comparisons(task)) for task in self.tasks]
        return self.cap * sum(number + 1 for number in numbers if number)

    @property
    def most(self) -> int:
        """The most trials that can start."""
        return min(self.total, self.budget.trials)


def plan(
    experiment: ExperimentFile,
    tasks: tuple[Task, ...],
    entries: Sequence[str] | None,
    operator: Operator,
    since: Since | None = None,
) -> Plan:
    """Return what to measure of the setup as it is now.

    Args:
        experiment: The experiment file.
        tasks: Those of its tasks to measure with.
        entries: What names the only rules to look at, as in ``rules`` of a task; None for
            all, while an empty sequence names none.
        operator: What changes the setup.
        since: What to compare the setup with, to look only at the rules that a change affects.

    Raises:
        ExperimentError: An entry, or one of a task, names no rule of the setup.
        SetupError: The setup or one of its files cannot be read.
    """
    setup = load_setup(experiment.root)
    # All tasks, because a rule that only a task left out now can exercise is not unexercised.
    found = scope(setup, experiment.tasks)
    affected = frozenset(setup.rules) if since is None else since.affected(setup)
    given = tuple(rule for rule in _given(setup, entries) if rule in affected)
    unaffected = len(setup.rules) - len(affected)
    limits = ["--rule names"] if entries is not None else []
    limits += ["are new or changed"] if unaffected else []
    exercised = _exercised(found, tasks, given)
    items = tuple(_items(setup, exercised, operator))
    suited = {rule for item in items for rule in item.target.rules}
    return Plan(
        tasks=tasks,
        items=items,
        idle={
            task.name: _why_idle(found.exercised[task.name], given, limits, operator)
            for task in tasks
            if all(task not in item.tasks for item in items)
        },
        unexercised=found.unexercised(given),
        unsuited=Counter(
            rule.path for rule in setup.rules if rule.id in exercised and rule.id not in suited
        ),
        cap=experiment.measure.trials,
        budget=experiment.budget,
        rules=len(setup.rules),
        unaffected=unaffected,
        narrowed=len(tasks) < len(experiment.tasks) or len(given) < len(setup.rules),
        since=since,
    )


def _given(setup: Setup, entries: Sequence[str] | None) -> tuple[Rule, ...]:
    """Return the rules that the entries name, or all for None, in the order of the setup."""
    if entries is None:
        return setup.rules
    found: set[Rule] = set()
    for entry in entries:
        rules = matching(setup, entry)
        if not rules:
            # Hidden first: a secret that was cut or escaped would no longer be recognised.
            shown = shorten(printable(Secrets().hide(entry)))
            message = (
                f"--rule {shown} matches no rule of the setup. Name a file or a folder ending in /,"
                " relative to the setup, or a rule's identifier, which changes with its text."
            )
            raise ExperimentError(message)
        found.update(rules)
    return tuple(rule for rule in setup.rules if rule in found)


def _exercised(
    found: Scope, tasks: Iterable[Task], given: Iterable[Rule]
) -> dict[str, tuple[Task, ...]]:
    """Return the tasks that exercise a rule, by its identifier; only rules to measure."""
    scopes = [(task, set(found.exercised[task.name])) for task in tasks]
    by_rule = {rule.id: tuple(t for t, rules in scopes if rule in rules) for rule in given}
    return {rule: exercising for rule, exercising in by_rule.items() if exercising}


def _items(
    setup: Setup, exercised: Mapping[str, tuple[Task, ...]], operator: Operator
) -> Iterator[Item]:
    alone = OPERATORS[operator.rule_by_rule] if operator.rule_by_rule else operator
    for path in dict.fromkeys(rule.path for rule in setup.rules if rule.id in exercised):
        text = read_text(setup.root, path)
        singles = {
            target.rules[0]: Item(alone, target, exercised[target.rules[0]])
            for target in alone.targets(path, text)
            if target.rules[0] in exercised
        }
        for target in operator.targets(path, text):
            tasks = {exercised.get(rule, ()) for rule in target.rules}
            parts = tuple(singles[rule] for rule in target.rules if rule in singles)
            # A task that exercises only some of the rules would blame, or clear, the others too.
            if len(tasks) > 1:
                yield from parts
            elif shared := tasks.pop():
                yield Item(operator, target, shared, parts if len(target.rules) > 1 else ())


def _why_idle(
    rules: Sequence[Rule], given: Iterable[Rule], limits: Sequence[str], operator: Operator
) -> str:
    if not rules:
        return "the setup has no rule that every session loads, and the task names none in rules"
    if set(rules).isdisjoint(given):
        return f"it exercises none of the rules that {' and that '.join(limits)}"
    return f"{operator.name} has nothing to change in the rules it exercises"


def passed(unchanged: Sequence[Outcome], changed: Sequence[Outcome]) -> str:
    """Return how often a task passed without a change and with it, by how its trials ended."""
    without, with_it = side(unchanged), side(changed)
    errors = len(unchanged) + len(changed) - without.trials - with_it.trials
    more = f", {count(errors, 'error')}" if errors else ""
    return (
        f"{without.passed} of {without.trials} passed without the change, "
        f"{with_it.passed} of {with_it.trials} with it{more}"
    )


def matter_only_together(section: Verdict, rules: int, alone: Sequence[Verdict]) -> bool:
    """Return whether a section is load-bearing although each of its rules alone is inert.

    Args:
        section: What was found of it.
        rules: How many it has.
        alone: What was found of those that were tried alone.
    """
    return (
        section is Verdict.LOAD_BEARING
        and len(alone) == rules
        and all(verdict is Verdict.INERT for verdict in alone)
    )


def together(comparisons: Iterable[Verdict]) -> Verdict:
    """Return the verdict on a change: one drop is enough, its absence takes all tasks."""
    verdicts = set(comparisons)
    if Verdict.LOAD_BEARING in verdicts:
        return Verdict.LOAD_BEARING
    return Verdict.INERT if verdicts == {Verdict.INERT} else Verdict.UNDECIDED


def exit_code(changes: Iterable[Verdict]) -> ExitCode:
    """Return what the verdicts on all changes come to, errors aside."""
    verdicts = set(changes)
    if Verdict.INERT in verdicts:
        return ExitCode.FINDINGS
    return ExitCode.BUDGET if Verdict.UNDECIDED in verdicts else ExitCode.NOTHING


@dataclass(frozen=True)
class Attempt:
    """An item whose change can be made, with a comparison for each of its tasks."""

    item: Item
    comparisons: tuple[Comparison, ...]
    parts: tuple[Attempt, ...]

    @property
    def verdict(self) -> Verdict:
        """What its comparisons say together."""
        return together(comparison.verdict for comparison in self.comparisons)

    @property
    def judged_parts(self) -> tuple[Attempt, ...]:
        """Its parts that are to be tried, which they are only when it is load-bearing."""
        return self.parts if self.verdict is Verdict.LOAD_BEARING else ()

    @property
    def is_redundant(self) -> bool:
        """Whether it is load-bearing although each of its rules alone is inert.

        They then matter only together, or with their heading, which goes with them.
        """
        parts = [part.verdict for part in self.parts]
        return matter_only_together(self.verdict, len(self.item.target.rules), parts)


@dataclass
class Measurement(Experiment):
    """One measurement: what is planned, and what has come of it so far."""

    plan: Plan
    attempts: tuple[Attempt, ...] = field(default=(), init=False)
    """What is tried at once, in the order of the setup."""

    def start(
        self, ready: Callable[[], None] | None = None, *, fresh: bool = False
    ) -> Generator[tuple[Comparison, Ended], None, None]:
        """Run the trials, and yield each with its comparison once it is recorded.

        First comes every item, in the order of the setup, and then the parts of those that are
        load-bearing. Where there is nothing to measure, nothing is frozen or run.

        Close the iterator (``contextlib.closing``) where it may be left early: the frozen copy of
        the setup exists until then.

        Args:
            ready: Called once, when the setup is frozen and nothing has been spent yet.
            fresh: Whether to ignore the trials of earlier runs.

        Raises:
            SetupError: A file of the frozen setup cannot be read.
            WorkspaceError: A copy of the setup cannot be made or removed.
            OutputError: A record or the manifest cannot be written.
        """
        if not self.plan.items:
            return
        with self.opened(ready):
            self.attempts = tuple(self._prepared(self.plan.items))
            if not fresh:
                self.use_earlier_trials()
            settings = self.experiment.measure
            # The parts count even if none is tried: how many there could be must not depend on
            # what the trials show.
            decision = Decision(settings.effect, settings.error, len(self.comparisons))
            yield from self._pass(decision)
            if self.outdated:  # the earlier trials are gone, and this cannot happen again
                yield from self._pass(decision)

    def _prepared(self, items: Iterable[Item]) -> Iterator[Attempt]:
        for item in items:
            prepared = (self.prepare(task, item.operator, item.target) for task in item.tasks)
            comparisons = tuple(comparison for comparison in prepared if comparison)
            parts = tuple(self._prepared(item.parts))
            if comparisons:
                yield Attempt(item, comparisons, parts)
            else:
                yield from parts

    def _pass(self, decision: Decision) -> Generator[tuple[Comparison, Ended], None, None]:
        """Try everything once, up to a stop or the trial that makes the earlier ones outdated."""
        before = self.outdated
        for attempt in self.judged():
            for comparison in attempt.comparisons:
                for ended in self.run(comparison, decision):
                    yield comparison, ended
                if self.stopped or self.outdated != before:
                    return
                if comparison.verdict is Verdict.LOAD_BEARING:
                    break

    def judged(self) -> Iterator[Attempt]:
        """Yield what is to be tried in turn: the parts only of what is load-bearing by then."""
        yield from self.attempts
        for attempt in self.attempts:
            yield from attempt.judged_parts

    def was_reached(self, attempt: Attempt) -> bool:
        """Return whether the change was tried, or need not be because no trial can be judged."""
        return any(c.changed or c.cannot_be_judged(self.cap) for c in attempt.comparisons)

    @property
    def refused(self) -> Counter[str]:
        """How many rules of a file were not tried: the change cannot be made, by its path."""
        tried = {rule for attempt in self.attempts for rule in attempt.item.target.rules}
        return Counter(
            item.target.path
            for item in self.plan.items
            for rule in item.target.rules
            if rule not in tried
        )

    @property
    def refused_alone(self) -> Counter[str]:
        """How many rules of a file were tried only with their load-bearing section, by its path.

        In any other section no rule is tried alone, so there is nothing missing.
        """
        return Counter(
            attempt.item.target.path
            for attempt in self.attempts
            if attempt.verdict is Verdict.LOAD_BEARING
            for _ in range(len(attempt.item.parts) - len(attempt.parts))
        )

    @property
    def exit_code(self) -> ExitCode:
        """What the trials so far come to."""
        attempts = list(self.judged())
        if self.stopped_by_errors or any(
            comparison.left_open_by_errors(self.cap)
            for attempt in attempts
            for comparison in attempt.comparisons
        ):
            return ExitCode.ERROR
        return exit_code(attempt.verdict for attempt in attempts)
