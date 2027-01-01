"""``black-temple measure``: the plan, a line per trial, and what was found of each rule."""

from __future__ import annotations

from functools import partial
from itertools import islice
from pathlib import Path
from typing import TYPE_CHECKING

from black_temple._commands._reports import Reports
from black_temple._commands._trials import (
    chosen,
    closing,
    compared,
    cost,
    expect_reader,
    kept,
    limits,
    not_copied,
    ran,
    records,
    report,
    requests_to_end_interrupt,
    telling_what_ran,
)
from black_temple._config import load_experiment_file
from black_temple._console import Line
from black_temple._exit_codes import ExitCode
from black_temple._findings import shorten
from black_temple._judge import Outcome
from black_temple._measure import (
    KINDS,
    NO_EFFECT,
    ONLY_TOGETHER,
    PICKED_LATER,
    UNEXERCISED,
    Measurement,
    passed,
    plan,
)
from black_temple._mutate.registry import OPERATORS
from black_temple._redact import Secrets
from black_temple._report import (
    NOT_TRIED,
    REFUSED,
    REFUSED_ALONE,
    UNSUITED,
    measurement_report,
    why_not_tried,
)
from black_temple._runner.contract import Reason
from black_temple._runner.registry import create_runner
from black_temple._series import CORRECT_ERRORS
from black_temple._stats import Verdict
from black_temple._text import count

if TYPE_CHECKING:
    import argparse
    from collections.abc import Iterator, Mapping

    from black_temple._commands._trials import Show
    from black_temple._console import Console
    from black_temple._experiment import Comparison
    from black_temple._measure import Attempt, Plan
    from black_temple._runner.contract import Runner
    from black_temple._trial import Ended

LISTED = 50
"""How many findings of one kind, or files of one list, are shown."""

_WIDTH = max(map(len, KINDS))


def run_measurement(arguments: argparse.Namespace, console: Console) -> ExitCode:
    """Measure the rules of a setup with the tasks of an experiment file and print the findings.

    An interrupt, or a request to end the program, removes the copies and is then passed on.

    Raises:
        BlackTempleError: The measurement cannot start or go on, nobody reads its output any more,
            or its report cannot be written or printed.
    """
    with requests_to_end_interrupt():
        reports = Reports.asked(arguments, console)
        experiment = load_experiment_file(Path(arguments.file))
        reports.expect_outside(experiment.records)
        runner = create_runner(experiment)
        # Only secrets: without the user's own names --rule would not find a rule again.
        show = Secrets(runner.secrets).hide
        tasks = chosen(experiment, arguments.task)
        since = compared(experiment, arguments.since, reports)
        operator = OPERATORS[arguments.operator]
        planned = plan(experiment, tasks, arguments.rule or None, operator, since)
        if not arguments.quiet:
            console.banner("Illidan Stormrage", "spectral sight")
        console.announce([*_describe(planned, runner, show), *reports.notices(show)])
        if arguments.dry_run:
            return ExitCode.NOTHING
        measurement = Measurement(experiment, runner, planned.cap, planned, without=reports.files)
        _try_all(measurement, arguments, console, show)
        narrowed = bool(arguments.task or arguments.rule or planned.unaffected)
        fields = partial(measurement_report, measurement, narrowed=narrowed)
        with reports.given(fields, kept(measurement, show)):
            console.lines(_findings(measurement, show))
            if not arguments.quiet:
                console.lines(_account(measurement, show, narrowed=narrowed))
            if measurement.stopped:
                stopped = f"Stopped after {ran(measurement, _most(planned))}: {measurement.stopped}"
                console.lines([Line(stopped)])
        return measurement.exit_code


def _try_all(
    measurement: Measurement, arguments: argparse.Namespace, console: Console, show: Show
) -> None:
    """Run the trials and print a line for each, with ``--quiet`` only for an error."""
    most = measurement.plan.most

    def ready() -> None:
        if measurement.omitted:  # also when quiet, because it changes what is measured
            console.announce([not_copied([show(path) for path in measurement.omitted])])
            expect_reader(console, measurement, most)

    with telling_what_ran(console, measurement, _most(measurement.plan), show):
        expect_reader(console, measurement, most)
        with closing(measurement.start(ready, fresh=arguments.fresh)) as trials:
            for comparison, ended in trials:
                # A failed trial is no news here: that is how a rule shows its effect.
                if not arguments.quiet or ended.trial.outcome is Outcome.ERROR:
                    console.lines(report(ended, _name(comparison, ended, show)))
                expect_reader(console, measurement, most)


def _most(planned: Plan) -> str:
    return f"at most {count(planned.total, 'trial')}"


def _name(comparison: Comparison, ended: Ended, show: Show) -> str:
    trial = ended.trial
    setup = "unchanged"
    if trial.variant:
        target = comparison.target
        setup = f"{shorten(show(target.path))}:{target.line} {comparison.operator.name}"
    return f"{show(trial.task.name)} {setup} {trial.number}"


# The plan


def _describe(planned: Plan, runner: Runner, show: Show) -> Iterator[Line]:
    """Yield what is going to happen and what it may spend."""
    if planned.since:
        yield Line(f"Since {show(planned.since.name)}: {_affected(planned)}")
    for task in planned.tasks:
        if task.name in planned.idle:
            yield Line(f"{show(task.name)}: nothing to measure, because {planned.idle[task.name]}.")
            continue
        first, more = planned.comparisons(task)
        then = f", then up to {more} more of single rules" if more else ""
        yield Line(f"{show(task.name)}: {count(first, 'comparison')}{then}")
    if not planned.items:
        return
    yield Line(
        f"Each ends as soon as it is settled, after at most {count(planned.cap, 'trial')} without "
        f"the change and {planned.cap} with it."
    )
    trials = count(planned.most, "trial")
    if planned.most < planned.total:
        trials += f" of the {planned.total} it could take"
    yield from limits(trials, planned.budget, runner, show)


def _affected(planned: Plan) -> str:
    """Return how much of the setup a change since the revision affects."""
    if not planned.rules:
        return "the setup has no rule, so there is nothing to measure."
    if planned.since and planned.since.everything:
        return "the experiment file changed or cannot be compared, so every rule is affected."
    affected = planned.rules - planned.unaffected
    if not affected:
        return "no rule is new or changed, so there is nothing to measure."
    verb = "is" if affected == 1 else "are"
    return f"{affected} of {count(planned.rules, 'rule')} {verb} new or changed."


# The findings


def _findings(measurement: Measurement, show: Show) -> Iterator[Line]:
    yield Line("")
    attempts = sorted(measurement.judged(), key=lambda a: (a.item.target.path, a.item.target.line))
    reached = [attempt for attempt in attempts if measurement.was_reached(attempt)]
    for kind in KINDS:
        found = [attempt for attempt in reached if attempt.verdict == kind]
        for attempt in found[:LISTED]:
            yield from _block(measurement, attempt, show)
        if len(found) > LISTED:
            more = f"... and {len(found) - LISTED} more; --rule and --task show a part of them"
            yield _row(kind, more)
    if missed := len(attempts) - len(reached):
        yield _row(Verdict.UNDECIDED, f"{count(missed, 'change')} not reached")
    for why, rules in (
        (UNEXERCISED, measurement.plan.unexercised),
        (UNSUITED, measurement.plan.unsuited),
        (REFUSED, measurement.refused),
        (REFUSED_ALONE, measurement.refused_alone),
    ):
        yield from _files(why, rules, show)
    if any(attempt.verdict is Verdict.INERT for attempt in attempts):
        yield Line(NO_EFFECT)


def _row(kind: str, text: str) -> Line:
    return Line(f"{kind:{_WIDTH}}  {text}")


def _files(why: str, rules: Mapping[str, int], show: Show) -> Iterator[Line]:
    """Yield a line for each file with the number of its rules and why they were not tried."""
    kind = NOT_TRIED[why]
    for path, number in islice(rules.items(), LISTED):
        reason = why_not_tried(why, number)
        yield _row(kind, f"{shorten(show(path))}  {count(number, 'rule')}: {reason}")
    if len(rules) > LISTED:
        yield _row(kind, f"... and {len(rules) - LISTED} more files")


def _block(measurement: Measurement, attempt: Attempt, show: Show) -> Iterator[Line]:
    """Yield what was found of one change, and the trials behind it."""
    target = attempt.item.target
    parts = [f"{shorten(show(target.path))}:{target.line}"]
    if target.heading:
        parts.append(f'"{shorten(show(target.heading))}"')
    # An identifier is never cut, because its end is what tells it apart and --rule takes it.
    rules = show(target.rules[0]) if len(target.rules) == 1 else count(len(target.rules), "rule")
    parts.append(f"{attempt.item.operator.name}, {rules}")
    yield _row(attempt.verdict, "  ".join(parts))
    is_open = attempt.verdict is Verdict.UNDECIDED
    for comparison in attempt.comparisons:
        if is_open or comparison.changed:
            sides = (comparison.unchanged, comparison.changed)
            trials = passed(*([trial.outcome for trial in side] for side in sides))
            yield Line(f"  {show(comparison.task.name)}: {trials}")
        # In a finding that another task has settled, only trials without a judgement matter.
        if comparison.left_open_by_errors(measurement.cap) or (
            is_open and comparison.verdict is Verdict.UNDECIDED
        ):
            yield Line(f"    {_why_undecided(measurement, comparison)}")
    if attempt.is_redundant:
        yield Line(f"  Each of its rules alone is inert: {ONLY_TOGETHER}")


def _why_undecided(measurement: Measurement, comparison: Comparison) -> str:
    """Return why the trials do not settle a comparison, and what to do about it."""
    unchanged, _ = comparison.sides
    cap, effect = measurement.cap, measurement.experiment.measure.effect
    if comparison.left_open_by_errors(cap):
        sides = (("without", comparison.unchanged), ("with", comparison.changed))
        lost = " and ".join(
            f"{errors} of {count(len(trials), 'trial')} {side} the change"
            for side, trials in sides
            if (errors := sum(trial.outcome is Outcome.ERROR for trial in trials))
        )
        return f"{lost} could not be judged. {CORRECT_ERRORS}"
    if comparison.cut:  # before the cap, which would otherwise get the blame for it
        # The trial's own reason is the budget either way; its session says which limit it met.
        failure = measurement.trials[-1].session.failure
        key = "cost" if failure and failure.reason is Reason.BUDGET else "minutes"
        return (
            f"The budget ended its last trial. Raise {key} in [budget], and the next run goes on "
            "from here."
        )
    if min(len(comparison.unchanged), len(comparison.changed)) >= cap:
        if unchanged.rate < effect:
            return (
                f"The unchanged setup passes less often than the effect, {effect:g}, so no such "
                "drop can show. Make the task easier, or lower effect in [measure]."
            )
        return f"Still open after {count(cap, 'trial')} of each. Raise trials in [measure]."
    return _why_ended(measurement)


def _why_ended(measurement: Measurement) -> str:
    """Return why the measurement ended before a comparison had all its trials."""
    if measurement.stopped_by_errors:
        return "Errors ended the measurement first. Correct them and run again."
    if measurement.stopped_by_unknown_cost:
        return (
            "The measurement ended first, because the cost of a trial is not known; see the last "
            "line."
        )
    return "The budget ended it first. Raise it, and the next run goes on from here."


# What it took


def _account(measurement: Measurement, show: Show, *, narrowed: bool) -> Iterator[Line]:
    if measurement.outdated:
        yield Line(
            "A trial reported another model or version than those of earlier runs, so these no "
            "longer count and the measurement started again."
        )
    if replayed := measurement.replayed:
        verb = "counts" if replayed == 1 else "count"
        yield Line(
            f"{count(replayed, 'trial')} of earlier runs {verb} again; --fresh ignores such trials."
        )
        if narrowed:
            yield Line(PICKED_LATER)
    if skipped := measurement.skipped:
        verb = "was" if skipped == 1 else "were"
        yield Line(
            f"{count(skipped, 'file')} among the records {verb} skipped: no record that can be "
            "read and relied on."
        )
    yield from cost(measurement.trials)
    if measurement.recorded:  # without a new trial the folder is empty
        yield from records(measurement, show)
