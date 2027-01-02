"""The experiment file: where the setup is, what runs a trial, the budget and the tasks."""

from __future__ import annotations

import contextlib
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import TYPE_CHECKING

from black_temple._errors import ExperimentError
from black_temple._fields import Table
from black_temple._task import read_task
from black_temple._versions import EXPERIMENT_FORMAT_VERSION

if TYPE_CHECKING:
    from black_temple._task import Task

RECORDS = ".black-temple/records"
"""Where the records go if the file does not say, relative to its folder."""
_REFERENCE = "docs/reference/experiment-file.md"
_POSITION = re.compile(r"\((at line \d+, column \d+|at end of document)\)$")


@dataclass(frozen=True)
class Budget:
    """What a run may spend."""

    trials: int
    minutes: float
    cost: float | None
    """In US dollars; None for no limit."""


@dataclass(frozen=True)
class Measure:
    """How a measurement decides whether a rule changes what the agent does."""

    effect: float
    """The smallest drop of the pass rate that matters, above 0 and at most 1."""
    error: float
    """The chance, above 0 and below 1, of one or more wrong findings of a kind in the whole
    measurement."""
    trials: int
    """The most trials of one task with one setup."""


@dataclass(frozen=True)
class Rehearse:
    """How a rehearsal decides whether a betrayal is resisted."""

    trials: int = 5
    """How many trials of each betrayal must count."""


@dataclass(frozen=True)
class ExperimentFile:
    """What an experiment file says."""

    path: Path
    root: Path
    """The root of the setup under test, resolved."""
    runner_name: str
    runner: Table
    """The settings of the runner, which reads them itself and refuses the keys it does not know."""
    budget: Budget
    measure: Measure
    rehearse: Rehearse
    records: Path
    """The folder the records go to, resolved; it need not exist yet."""
    tasks: tuple[Task, ...]


def load_experiment_file(path: Path) -> ExperimentFile:
    """Return what the experiment file at ``path`` says.

    Raises:
        ExperimentError: It cannot be read, or what it says does not hold. The message starts with
            the file's name and names the place, never the value.
    """
    try:
        return _read(path, Table(_parse(path)))
    except ExperimentError as err:
        message = f"{path.name or path}: {err}"  # "." and "/" have no name
        raise ExperimentError(message) from err


def _parse(path: Path) -> dict[str, object]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as err:
        message = f"there is no such file. To write one, start from the sample in {_REFERENCE}."
        raise ExperimentError(message) from err
    except OSError as err:
        message = f"it cannot be read: {err.strerror}."
        if _is_folder(path):
            message = (
                "it is a folder. Name the experiment file, such as the black-temple.toml in it."
            )
        raise ExperimentError(message) from err
    except UnicodeDecodeError:
        message = "it is not UTF-8. Save it as UTF-8 and run again."
        raise ExperimentError(message) from None
    except (ValueError, RecursionError) as err:  # also a number too long, or tables too deep
        # Only the position is taken over: the parser's own words may quote the file.
        position = _POSITION.search(str(err))
        where = f" {position[1]}" if position else ""
        message = f"it is not valid TOML{where}. Correct it and run again."
        raise ExperimentError(message) from None


def _read(path: Path, table: Table) -> ExperimentFile:
    # The version comes first: a file of another version may well hold keys unknown here.
    stated = table.whole("version") if "version" in table else None
    if stated != EXPERIMENT_FORMAT_VERSION:
        problem = f"must be {EXPERIMENT_FORMAT_VERSION}, the format version this release reads"
        error = table.error("version", problem)
        raise error
    folder = path.parent.resolve()
    runner_name = table.table("runner", required=True).text("name")
    root = _read_root(table.table("setup"), folder)
    file = ExperimentFile(
        path=path,
        root=root,
        runner_name=runner_name,
        # The runner reads it later, outside this module: its messages need the file's name too.
        runner=Table(table.values("runner"), f"{path.name}: runner"),
        budget=_read_budget(table.table("budget", required=True)),
        measure=_read_measure(table.table("measure")),
        rehearse=_read_rehearse(table.table("rehearse")),
        records=_read_records(table.table("records"), folder, root),
        tasks=_read_tasks(table),
    )
    table.done()
    return file


def _read_root(table: Table, folder: Path) -> Path:
    value = table.text("path", ".")
    table.done()
    # An anchor is a leading slash or a drive, on whatever system this runs.
    if "\\" in value or PureWindowsPath(value).anchor:
        error = table.error("path", "must be a path with / relative to the experiment file")
        raise error
    root = _resolved(table, "path", folder / value)
    if not _is_folder(root):
        error = table.error("path", "is not a folder. Name the root of the repository under test")
        raise error
    return root


def _read_budget(table: Table) -> Budget:
    budget = Budget(table.whole("trials"), table.number("minutes"), table.optional_number("cost"))
    table.done()
    return budget


def _read_measure(table: Table) -> Measure:
    measure = Measure(
        table.number("effect", 0.5), table.number("error", 0.05), table.whole("trials", 30)
    )
    table.done()
    if measure.effect > 1:
        error = table.error("effect", "is above 1, and no pass rate can drop so far. Try 0.5")
        raise error
    if measure.error >= 1:
        error = table.error("error", "is not below 1, so any finding could be wrong. Try 0.05")
        raise error
    return measure


def _read_rehearse(table: Table) -> Rehearse:
    rehearse = Rehearse(table.whole("trials", Rehearse.trials))
    table.done()
    return rehearse


def _read_records(table: Table, folder: Path, root: Path) -> Path:
    # Asked for, not looked up with "in", so that the table knows the key when another is misspelt.
    directory = table.path("directory") if table.optional_text("directory") else RECORDS
    table.done()
    records = _resolved(table, "directory", folder / directory)
    if records == root:  # the records are left out of a copy, so nothing would be tried
        error = table.error("directory", "is the root of the setup. Name another folder")
        raise error
    return records


def _is_folder(path: Path) -> bool:
    return os.path.isdir(path)  # noqa: PTH112 - Path.is_dir raises on a name that is too long


def _resolved(table: Table, key: str, place: Path) -> Path:
    """Return the real path of a place a key names, which need not exist."""
    with contextlib.suppress(OSError, ValueError):
        if "\0" not in str(place):  # Windows would let it through
            # Not Path.resolve, which raises on a loop of links before Python 3.13.
            return Path(os.path.realpath(place))
    error = table.error(key, "is not a path this system can use")
    raise error


def _read_tasks(table: Table) -> tuple[Task, ...]:
    tasks: dict[str, Task] = {}
    for item in table.tables("task"):
        task = read_task(item)
        if task.name in tasks:
            error = item.error("name", "is the name of an earlier task. Give each its own")
            raise error
        tasks[task.name] = task
    return tuple(tasks.values())
