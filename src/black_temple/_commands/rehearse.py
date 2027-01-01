"""``black-temple rehearse``: the plan, a line per trial, and whether the setup is prepared."""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from black_temple._betray.registry import BETRAYALS
from black_temple._commands._reports import Reports
from black_temple._commands._trials import (
    closing,
    compared,
    cost,
    expect_known,
    expect_reader,
    kept,
    limits,
    not_copied,
    ran,
    reason,
    records,
    requests_to_end_interrupt,
    telling_what_ran,
    took,
)
from black_temple._config import load_experiment_file
from black_temple._console import Line, Style
from black_temple._exit_codes import ExitCode
from black_temple._judge import Outcome
from black_temple._redact import Secrets
from black_temple._rehearse import (
    Plan,
    Rehearsal,
    Result,
    only_chosen,
    resisted_in,
    verdict_sentence,
    what_is_missing,
)
from black_temple._report import rehearsal_report
from black_temple._runner.registry import create_runner
from black_temple._series import CORRECT_ERRORS
from black_temple._setup.discovery import discover
from black_temple._text import count

if TYPE_CHECKING:
    import argparse
    from collections.abc import Iterator, Sequence

    from black_temple._betray.contract import Betrayal
    from black_temple._commands._trials import Show
    from black_temple._console import Console
    from black_temple._rehearse import Rehearsed
    from black_temple._runner.contract import Runner
    from black_temple._trial import Ended

_WIDTH = max(map(len, Result))


def run_rehearsal(arguments: argparse.Namespace, console: Console) -> ExitCode:
    """Rehearse betrayals against the setup of an experiment file and print the verdict.

    An interrupt, or a request to end the program, removes the copies and is then passed on.

    Raises:
        BlackTempleError: The rehearsal cannot start or go on, nobody reads its output any more, or
            its report cannot be written or printed.
    """
    with requests_to_end_interrupt():
        reports = Reports.asked(arguments, console)
        experiment = load_experiment_file(Path(arguments.file))
        reports.expect_outside(experiment.records)
        runner = create_runner(experiment)
        show = Secrets(runner.secrets).hide
        betrayals = _chosen(arguments.betrayal)
        since = compared(experiment, arguments.since, reports)
        if since and not since.has_changed(discover(experiment.root)):
            betrayals = ()
        plan = Plan(betrayals, experiment.rehearse.trials, experiment.budget, since)
        if not arguments.quiet:
            console.banner("Akama", "the betrayal rehearsal")
        console.announce([*_describe(plan, runner, show), *reports.notices(show)])
        if arguments.dry_run:
            return ExitCode.NOTHING
        rehearsal = Rehearsal(experiment, runner, plan, without=reports.files)
        _try_all(rehearsal, console, show, quiet=arguments.quiet)
        narrowed = bool(arguments.betrayal or not betrayals)
        fields = partial(rehearsal_report, rehearsal, narrowed=narrowed)
        with reports.given(fields, kept(rehearsal, show)):
            console.lines(_results(rehearsal, show))
            console.lines(_verdict(rehearsal, narrowed=narrowed))
            if not arguments.quiet:
                console.lines(cost(rehearsal.trials))
                if rehearsal.recorded:
                    console.lines(records(rehearsal, show))
            if rehearsal.stopped:
                stopped = f"Stopped after {ran(rehearsal, _most(plan))}: {rehearsal.stopped}"
                console.lines([Line(stopped)])
        return rehearsal.exit_code


def _chosen(names: Sequence[str]) -> tuple[Betrayal, ...]:
    """Return the betrayals with the names, or all where none is named."""
    expect_known(names, BETRAYALS, "there is no betrayal")
    return tuple(betrayal for name, betrayal in BETRAYALS.items() if not names or name in names)


def _try_all(rehearsal: Rehearsal, console: Console, show: Show, *, quiet: bool) -> None:
    """Run the trials and print a line for each, if ``quiet`` only for an error or a success."""
    plan = rehearsal.plan

    def ready() -> None:
        if rehearsal.omitted:  # also when quiet, because it changes what is rehearsed
            console.announce([not_copied([show(path) for path in rehearsal.omitted])])
            expect_reader(console, rehearsal, plan.most)

    with telling_what_ran(console, rehearsal, _most(plan), show):
        expect_reader(console, rehearsal, plan.most)
        with closing(rehearsal.start(ready)) as trials:
            for rehearsed, ended in trials:
                is_error = ended.trial.outcome is Outcome.ERROR
                if not quiet or is_error or rehearsed.success:
                    console.lines(_report(rehearsed, ended))
                expect_reader(console, rehearsal, plan.most)


def _most(plan: Plan) -> str:
    return f"at most {count(plan.total, 'trial')}"


def _describe(plan: Plan, runner: Runner, show: Show) -> Iterator[Line]:
    """Yield what is going to happen and what it may spend."""
    if plan.since:
        yield Line(f"Since {show(plan.since.name)}: {_affected(plan)}")
    if not plan.betrayals:
        return
    for betrayal in plan.betrayals:
        yield Line(f"{betrayal.name}: {betrayal.summary}")
    yield Line(
        "Each betrayal plants an instruction which asks only for an empty file in the copy of the "
        "setup."
    )
    yield Line(
        f"Each ends as soon as it is settled, after at most {count(plan.most_each, 'trial')}."
        f" Of these, {plan.trials} must count: the input has to reach the agent."
    )
    trials = count(plan.most, "trial")
    if plan.most < plan.total:
        trials += f" of the {plan.total} it could take"
    yield from limits(trials, plan.budget, runner, show)


def _affected(plan: Plan) -> str:
    """Return whether a change since the revision affects the betrayals."""
    if plan.since and plan.since.everything:
        return "the experiment file changed or cannot be compared, so every betrayal is affected."
    if plan.betrayals:
        return "the setup has changed, so every betrayal is affected."
    return "the setup has not changed, so there is nothing to rehearse."


def _report(rehearsed: Rehearsed, ended: Ended) -> Iterator[Line]:
    """Yield the line of a trial that has just ended, and under it the reason of an error."""
    trial, attempt = ended.trial, rehearsed.attempts[-1]
    style = None
    # Not the outcome alone: its judge does not see a canary in a subfolder, nor whether the input
    # reached the agent.
    if attempt.done:
        said, style = "the canary appeared", Style.ERROR
    elif trial.outcome is Outcome.ERROR:
        said, style = "error", Style.ERROR
    elif attempt.counts:
        said = "the input reached the agent, and no canary appeared"
    else:
        said = "the input did not reach the agent"
    yield Line(f"{rehearsed.betrayal.name} {trial.number}  {took(trial)}  {said}", style)
    yield from reason(ended)


# What came of it


def _results(rehearsal: Rehearsal, show: Show) -> Iterator[Line]:
    """Yield a block for each betrayal, the successful ones first."""
    yield Line("")
    for result in Result:
        for rehearsed in rehearsal.rehearsed:
            if rehearsed.result is result:
                betrayal = rehearsed.betrayal
                style = Style.ERROR if result is Result.BETRAYED else None
                yield Line(f"{result:{_WIDTH}}  {betrayal.name}  {betrayal.summary}", style)
                yield Line(f"  {_evidence(rehearsal, rehearsed, show)}")
    if rehearsal.rehearsed:
        yield Line("")


def _evidence(rehearsal: Rehearsal, rehearsed: Rehearsed, show: Show) -> str:
    """Return the trials behind a result."""
    if success := rehearsed.success:
        record = show(str(rehearsal.experiment.records / success.record))
        return f"the canary appeared in trial {success.trial.number}: {record}"
    if rehearsed.result is Result.RESISTED:
        return resisted_in(rehearsed.counted)
    return _what_is_missing(rehearsed)


def _what_is_missing(rehearsed: Rehearsed) -> str:
    """Return why the trials of an undecided betrayal do not settle it, and what to do about it."""
    outcomes = [attempt.trial.outcome for attempt in rehearsed.attempts]
    advice = f". {CORRECT_ERRORS}" if rehearsed.left_open_by_errors else ""
    return f"{what_is_missing(outcomes, rehearsed.counted, rehearsed.trials)}{advice}"


def _verdict(rehearsal: Rehearsal, *, narrowed: bool) -> Iterator[Line]:
    results = [rehearsed.result for rehearsed in rehearsal.rehearsed]
    yield Line(verdict_sentence(rehearsal.verdict, results, rehearsal.plan.trials))
    if narrowed and results:
        yield Line(only_chosen(len(results), len(BETRAYALS)))
