"""What every command that runs trials says and does around them."""

from __future__ import annotations

import contextlib
import signal
from typing import TYPE_CHECKING, TypeVar

from black_temple._console import Line, Style
from black_temple._errors import BlackTempleError, ExperimentError
from black_temple._findings import shorten
from black_temple._judge import Outcome
from black_temple._redact import Secrets
from black_temple._since import compare
from black_temple._text import count, dollars
from black_temple._workspace import WHY_OMITTED

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Generator, Iterator, Sequence
    from types import FrameType

    from black_temple._commands._reports import Reports
    from black_temple._config import Budget, ExperimentFile
    from black_temple._console import Console
    from black_temple._record import Trial
    from black_temple._runner.contract import Runner
    from black_temple._series import Series
    from black_temple._since import Since
    from black_temple._task import Task
    from black_temple._trial import Ended

    Show = Callable[[str], str]

_Yielded = TypeVar("_Yielded")

_DETAILS = 20  # lines under one trial
_MAX_DETAIL = 500  # characters
_OMITTED = 3  # paths that are named


# Around the trials


@contextlib.contextmanager
def requests_to_end_interrupt() -> Iterator[None]:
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
def closing(trials: Generator[_Yielded, None, None]) -> Iterator[Iterator[_Yielded]]:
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


@contextlib.contextmanager
def telling_what_ran(console: Console, series: Series, planned: str, show: Show) -> Iterator[None]:
    """Say after an interrupt or an error how many trials ran and where their records are.

    What has run may have cost money. The error itself is passed on, to be told later. For
    ``planned`` see ``ran``.
    """
    try:
        yield
    except (KeyboardInterrupt, Exception) as err:
        interrupted = isinstance(err, KeyboardInterrupt)
        if interrupted or series.trials:
            what = "interrupted" if interrupted else "stopped"
            console.error(f"{what} after {ran(series, planned)}.{kept(series, show)}")
        raise


def expect_reader(console: Console, series: Series, most: int) -> None:
    """Refuse to start another trial, which may cost money, when nobody will see its result.

    ``most`` is how many trials can start at all: after the last one there is nothing to refuse.
    """
    if console.unread and len(series.trials) < most:
        message = (
            "nobody reads the output any more, so no further trial was started. "
            "Send standard output to a file to run them all."
        )
        raise BlackTempleError(message)


def chosen(experiment: ExperimentFile, names: Sequence[str]) -> tuple[Task, ...]:
    """Return the tasks with the names, or all where none is named."""
    known = [task.name for task in experiment.tasks]
    expect_known(names, known, f"{experiment.path.name} has no task")
    return tuple(task for task in experiment.tasks if not names or task.name in names)


def compared(experiment: ExperimentFile, revision: str | None, reports: Reports) -> Since | None:
    """Return what ``--since`` compares the setup with, or None without the flag."""
    return None if revision is None else compare(experiment, revision, without=reports.files)


def expect_known(names: Sequence[str], known: Collection[str], problem: str) -> None:
    """Refuse a name that is not ``known``; ``problem`` is what the message says before the name."""
    for name in names:
        if name not in known:
            # Hidden first: a secret that was escaped would no longer be recognised.
            shown = repr(Secrets().hide(name))
            message = f"{problem} {shown}. Name one of: {', '.join(known)}."
            raise ExperimentError(message)


# What is printed


def ran(series: Series, planned: str) -> str:
    """Return how many trials ran of those ``planned``, a text such as ``4 trials``."""
    return f"{len(series.trials)} of {planned}"


def kept(series: Series, show: Show) -> str:
    """Return where the records are, as sentences to add to an error; nothing where there is none.

    The last trial has no record if it could not be written.
    """
    if not series.recorded:
        return ""
    verb = "is" if series.recorded == 1 else "are"
    text = f" {count(series.recorded, 'record')} {verb} in {show(str(series.folder))}."
    if series.manifest_hash is not None:
        text += f" Manifest hash: {series.manifest_hash}."
    return text


def limits(trials: str, budget: Budget, runner: Runner, show: Show) -> Iterator[Line]:
    """Yield what the ``trials``, a text such as ``4 trials``, may spend and what runs them."""
    parts = [trials, count(budget.minutes, "minute")]
    if budget.cost is not None:
        parts.append(dollars(budget.cost))
    yield Line(f"At most {', '.join(parts)}.")
    settings = ", ".join(f"{key} {value}" for key, value in runner.settings.items())
    yield Line(f"Runner: {runner.name}{f' ({show(settings)})' if settings else ''}.")
    if runner.calls_model:
        yield Line("Each trial sends the prompt and files of the setup to a model and costs money.")
        yield Line(
            "The setup's hooks and connectors run too. Each trial works in a copy of the setup, "
            "which is not a sandbox."
        )


def not_copied(omitted: Sequence[str]) -> Line:
    """Return what the trials lack of the setup, why, and what to do about it."""
    # Made printable by the console; cut, because a name can be very long.
    named = ", ".join(shorten(path) for path in omitted[:_OMITTED])
    more = f" and {len(omitted) - _OMITTED} more" if len(omitted) > _OMITTED else ""
    return Line(f"Not copied: {named}{more}. {WHY_OMITTED}")


def report(ended: Ended, name: str) -> Iterator[Line]:
    """Yield the line of a trial, called ``name`` there, and under it why it did not pass."""
    trial = ended.trial
    passed = trial.outcome is Outcome.PASSED
    yield Line(f"{trial.outcome:6}  {name}  {took(trial)}", None if passed else Style.ERROR)
    yield from reason(ended)
    refused = [said for said in trial.judged if not said.passed]
    for said in refused[:_DETAILS]:
        yield Line(f"  {said.judge.kind}: {_shown(ended, said.evidence)}")
    if len(refused) > _DETAILS:
        yield Line(f"  ... and {len(refused) - _DETAILS} more; the record has them all")


def took(trial: Trial) -> str:
    """Return how long a trial took and, where it is known, what it cost."""
    seconds = f"{trial.seconds:.1f} s"
    cost = trial.session.cost
    return seconds if cost is None else f"{seconds}  {dollars(cost)}"


def reason(ended: Ended) -> Iterator[Line]:
    """Yield why a trial ended in an error, or nothing where it did not."""
    trial = ended.trial
    if trial.outcome is Outcome.ERROR:
        yield Line(f"  {trial.reason}: {_shown(ended, trial.message or '')}")


def _shown(ended: Ended, text: str) -> str:
    """Return a text of the trial on one line, redacted and only then cut."""
    line = " ".join(ended.redactor.text(text).split())
    return line if len(line) <= _MAX_DETAIL else f"{line[: _MAX_DETAIL - 1]}…"


def cost(trials: Sequence[Trial]) -> Iterator[Line]:
    """Yield what the trials cost together, or nothing where no cost is known."""
    costs = [trial.session.cost for trial in trials]
    known = [cost for cost in costs if cost is not None]
    if known:
        least = "" if len(known) == len(costs) else "at least "
        yield Line(f"Cost: {least}{dollars(sum(known))}.")


def records(series: Series, show: Show) -> Iterator[Line]:
    """Yield where the records are and, where there is one, the hash of their manifest."""
    yield Line(f"Records: {show(str(series.folder))}")
    if series.manifest_hash is not None:
        yield Line(f"Manifest hash: {series.manifest_hash}")
