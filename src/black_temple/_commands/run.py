"""``black-temple run``: the plan, a line per trial, and what came of it."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from black_temple._commands._trials import (
    chosen,
    closing,
    cost,
    expect_reader,
    limits,
    not_copied,
    ran,
    report,
    requests_to_end_interrupt,
    telling_what_ran,
)
from black_temple._config import load_experiment_file
from black_temple._console import Line
from black_temple._exit_codes import ExitCode
from black_temple._judge import Outcome
from black_temple._redact import Secrets
from black_temple._run import Plan, Run
from black_temple._runner.registry import create_runner
from black_temple._text import count

if TYPE_CHECKING:
    import argparse
    from collections.abc import Iterator

    from black_temple._commands._trials import Show
    from black_temple._console import Console
    from black_temple._runner.contract import Runner
    from black_temple._trial import Ended


def run_tasks(arguments: argparse.Namespace, console: Console) -> ExitCode:
    """Run the tasks of an experiment file and print what came of it.

    An interrupt, or a request to end the program, removes the copies and is then passed on.

    Raises:
        BlackTempleError: The run cannot start or go on, or nobody reads its output any more.
    """
    with requests_to_end_interrupt():
        experiment = load_experiment_file(Path(arguments.file))
        runner = create_runner(experiment)
        show = Secrets(runner.secrets).hide
        plan = Plan(chosen(experiment, arguments.task), experiment.budget)
        if not arguments.quiet:
            console.banner("Supremus", "the proving ground")
        console.lines(_describe(plan, runner, show))
        if arguments.dry_run:
            return ExitCode.NOTHING
        run = Run(experiment, runner, plan)
        planned = count(plan.total, "trial")

        def ready() -> None:
            if run.omitted:  # also when quiet, because it changes what is measured
                console.lines([not_copied([show(path) for path in run.omitted])])
                expect_reader(console, run, plan.most)

        with telling_what_ran(console, run, planned, show):
            expect_reader(console, run, plan.most)
            with closing(run.start(ready)) as trials:
                for ended in trials:
                    if not arguments.quiet or ended.trial.outcome is not Outcome.PASSED:
                        console.lines(_report(ended, show))
                    expect_reader(console, run, plan.most)
        if not arguments.quiet:
            console.lines(_summary(run, show))
        if run.stopped:
            console.lines([Line(f"Stopped after {ran(run, planned)}: {run.stopped}")])
        return run.exit_code


def _describe(plan: Plan, runner: Runner, show: Show) -> Iterator[Line]:
    """Yield what is going to happen and what it may spend."""
    for task in plan.tasks:
        yield Line(f"{show(task.name)}: {count(task.trials, 'trial')}")
    trials = count(plan.most, "trial")
    if plan.most < plan.total:
        trials += f" of the {plan.total} above"
    yield from limits(trials, plan.budget, runner, show)


def _report(ended: Ended, show: Show) -> Iterator[Line]:
    trial = ended.trial
    return report(ended, f"{show(trial.task.name)} {trial.number}/{trial.task.trials}")


def _summary(run: Run, show: Show) -> Iterator[Line]:
    yield Line("")
    for task in run.plan.tasks:
        outcomes = [trial.outcome for trial in run.trials if trial.task.name == task.name]
        parts = [f"{outcomes.count(Outcome.PASSED)} of {task.trials} passed"]
        if failed := outcomes.count(Outcome.FAILED):
            parts.append(f"{failed} failed")
        if errors := outcomes.count(Outcome.ERROR):
            parts.append(count(errors, "error"))
        if missing := task.trials - len(outcomes):
            parts.append(f"{missing} not run")
        yield Line(f"{show(task.name)}: {', '.join(parts)}")
    yield from cost(run.trials)
    yield Line(f"Records: {show(str(run.folder))}")
