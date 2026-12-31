"""``black-temple run``: the plan, a line per trial, and what came of it."""

from __future__ import annotations

import contextlib
import signal
from pathlib import Path
from typing import TYPE_CHECKING

from black_temple._config import load_experiment_file
from black_temple._console import Line, Style
from black_temple._errors import BlackTempleError, ExperimentError
from black_temple._exit_codes import ExitCode
from black_temple._findings import shorten
from black_temple._judge import Outcome
from black_temple._run import Plan, Run
from black_temple._runner.registry import create_runner
from black_temple._text import count, dollars

if TYPE_CHECKING:
    import argparse
    from collections.abc import Callable, Generator, Iterator, Sequence
    from types import FrameType

    from black_temple._config import ExperimentFile
    from black_temple._console import Console
    from black_temple._runner.contract import Runner
    from black_temple._task import Task
    from black_temple._trial import Ended

_DETAILS = 20  # lines under one trial
_MAX_DETAIL = 500  # characters
_OMITTED = 3  # paths that are named


def run_tasks(arguments: argparse.Namespace, console: Console) -> ExitCode:
    """Run the tasks of an experiment file and print what came of it.

    An interrupt, or a request to end the program, removes the copies and is then passed on.

    Raises:
        BlackTempleError: The run cannot start or go on, or nobody reads its output any more.
    """
    with _requests_to_end_interrupt():
        experiment = load_experiment_file(Path(arguments.file))
        runner = create_runner(experiment)
        plan = Plan(_chosen(experiment, arguments.task), experiment.budget)
        if not arguments.quiet:
            console.banner("Supremus", "the proving ground")
        console.lines(_describe(plan, runner))
        if arguments.dry_run:
            return ExitCode.NOTHING
        run = Run(experiment, runner, plan)

        def ready() -> None:
            if run.omitted:  # also when quiet, because it changes what is measured
                console.lines([_not_copied(run.omitted)])
                _expect_reader(console, run)

        try:
            _expect_reader(console, run)
            with _closing(run.start(ready)) as trials:
                for ended in trials:
                    if not arguments.quiet or ended.trial.outcome is not Outcome.PASSED:
                        console.lines(_report(ended))
                    _expect_reader(console, run)
        except (KeyboardInterrupt, Exception) as err:
            # What has run may have cost money, so say where it is; the error itself is told later.
            interrupted = isinstance(err, KeyboardInterrupt)
            if interrupted or run.trials:
                kept = ""
                if run.recorded:  # the last trial has no record if it could not be written
                    verb = "is" if run.recorded == 1 else "are"
                    kept = f" {count(run.recorded, 'record')} {verb} in {run.folder}."
                what = "interrupted" if interrupted else "stopped"
                console.error(f"{what} after {_ran(run)}.{kept}")
            raise
        if not arguments.quiet:
            console.lines(_summary(run))
        if run.stopped:
            console.lines([Line(f"Stopped after {_ran(run)}: {run.stopped}")])
        return run.exit_code


@contextlib.contextmanager
def _requests_to_end_interrupt() -> Iterator[None]:
    """Turn a request to end the program into an interrupt, which cleans up on its way out."""
    before: dict[int, Callable[[int, FrameType | None], object] | int | None] = {}

    def interrupt(_number: int, _frame: FrameType | None) -> None:
        # A terminal that closes may ask twice; the second time would interrupt the cleaning up.
        for number in before:
            signal.signal(number, signal.SIG_IGN)
        raise KeyboardInterrupt

    try:
        for name in ("SIGTERM", "SIGHUP"):  # Windows has no SIGHUP
            number = getattr(signal, name, None)
            # Ignored on entry, as nohup does it, it stays ignored.
            if number is not None and signal.getsignal(number) is not signal.SIG_IGN:
                before[number] = signal.getsignal(number)
                signal.signal(number, interrupt)
        yield
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)


@contextlib.contextmanager
def _closing(trials: Generator[Ended, None, None]) -> Iterator[Iterator[Ended]]:
    """Remove the copies on the way out; a failure to do so becomes a note of what went wrong."""
    try:
        yield trials
    except BaseException as err:
        try:
            trials.close()
        except BlackTempleError as left:
            for message in (str(left), *getattr(left, "__notes__", ())):
                err.add_note(message)
        raise


def _expect_reader(console: Console, run: Run) -> None:
    """Refuse to start another trial, which may cost money, when nobody will see its result."""
    if console.unread and len(run.trials) < run.plan.most:
        message = (
            "nobody reads the output any more, so no further trial was started. "
            "Send the output to a file to run them all."
        )
        raise BlackTempleError(message)


def _ran(run: Run) -> str:
    return f"{len(run.trials)} of {count(run.plan.total, 'trial')}"


def _chosen(experiment: ExperimentFile, names: Sequence[str]) -> tuple[Task, ...]:
    """Return the tasks with the names, or all where none is named."""
    known = [task.name for task in experiment.tasks]
    for name in names:
        if name not in known:
            message = (
                f"{experiment.path.name} has no task {name!r}. Name one of: {', '.join(known)}."
            )
            raise ExperimentError(message)
    return tuple(task for task in experiment.tasks if not names or task.name in names)


def _describe(plan: Plan, runner: Runner) -> Iterator[Line]:
    """Yield what is going to happen and what it may spend."""
    for task in plan.tasks:
        yield Line(f"{task.name}: {count(task.trials, 'trial')}")
    trials = count(plan.most, "trial")
    if plan.most < plan.total:
        trials += f" of the {plan.total} above"
    limits = [trials, count(plan.budget.minutes, "minute")]
    if plan.budget.cost is not None:
        limits.append(dollars(plan.budget.cost))
    yield Line(f"At most {', '.join(limits)}.")
    settings = ", ".join(f"{key} {value}" for key, value in runner.settings.items())
    yield Line(f"Runner: {runner.name}{f' ({settings})' if settings else ''}.")
    if runner.calls_model:
        yield Line("Each trial sends the prompt and files of the setup to a model and costs money.")
        yield Line(
            "The setup's hooks and connectors run too. Each trial works in a copy of the setup, "
            "which is not a sandbox."
        )


def _not_copied(omitted: Sequence[str]) -> Line:
    """Return what the trials lack of the setup, why, and what to do about it."""
    # Made printable by the console; cut, because a name can be very long.
    named = ", ".join(shorten(path) for path in omitted[:_OMITTED])
    more = f" and {len(omitted) - _OMITTED} more" if len(omitted) > _OMITTED else ""
    return Line(
        f"Not copied: {named}{more}. Nested repositories, virtual environments, folders that tools "
        "fill, and links that are absolute, lead out of the setup or cannot be made here are no "
        "part of a trial. If a task needs them, put the files into the setup."
    )


def _report(ended: Ended) -> Iterator[Line]:
    """Yield the line of a trial, and under it why it did not pass."""
    trial = ended.trial
    parts = [
        f"{trial.outcome:6}",
        f"{trial.task.name} {trial.number}/{trial.task.trials}",
        f"{trial.seconds:.1f} s",
    ]
    if trial.session.cost is not None:
        parts.append(dollars(trial.session.cost))
    passed = trial.outcome is Outcome.PASSED
    yield Line("  ".join(parts), None if passed else Style.ERROR)
    if trial.outcome is Outcome.ERROR:
        yield Line(f"  {trial.reason}: {_shown(ended, trial.message or '')}")
    refused = [said for said in trial.judged if not said.passed]
    for said in refused[:_DETAILS]:
        yield Line(f"  {said.judge.kind}: {_shown(ended, said.evidence)}")
    if len(refused) > _DETAILS:
        yield Line(f"  ... and {len(refused) - _DETAILS} more; the record has them all")


def _shown(ended: Ended, text: str) -> str:
    """Return a text of the trial on one line, redacted and only then cut."""
    line = " ".join(ended.redactor.text(text).split())
    return line if len(line) <= _MAX_DETAIL else f"{line[: _MAX_DETAIL - 1]}…"


def _summary(run: Run) -> Iterator[Line]:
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
        yield Line(f"{task.name}: {', '.join(parts)}")
    costs = [trial.session.cost for trial in run.trials]
    known = [cost for cost in costs if cost is not None]
    if known:
        least = "" if len(known) == len(costs) else "at least "
        yield Line(f"Cost: {least}{dollars(sum(known))}.")
    yield Line(f"Records: {run.folder}")
