"""The cache: trials of earlier runs that count again, because nothing they depend on has changed.

There is no second store: the records are all there is, and this module only reads them.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from black_temple._attest import MANIFEST, file_hash
from black_temple._errors import BlackTempleError
from black_temple._fields import Table
from black_temple._judge import Outcome
from black_temple._record import (
    STARTED,
    Filed,
    fits_hash,
    read_file,
    read_record,
    runner_fields,
    task_fields,
)
from black_temple._runner.contract import Session
from black_temple._setup.discovery import is_junction

if TYPE_CHECKING:
    from collections.abc import Collection, Iterator, Mapping, Sequence

    from black_temple._redact import Redactor
    from black_temple._runner.contract import Runner
    from black_temple._task import Task


@dataclass(frozen=True)
class Tried:
    """What a trial tried: one task with one setup."""

    task: Task
    setup_hash: str
    operator: str | None
    """What made the variant; None for the unchanged setup."""


@dataclass(frozen=True)
class Earlier:
    """The trials of earlier runs that count again."""

    trials: Mapping[Tried, Sequence[Filed]] = field(default_factory=dict)
    """How they ended, in the order they ran, and their records; never an error."""
    reported: tuple[str | None, str | None] | None = None
    """The model and version all of them have, as their records state them; None without a trial."""
    skipped: int = 0
    """How many files are no record that can be read and relied on."""

    def fit(self, runner: Mapping[str, object], *, error: bool) -> bool:
        """Return whether they had the model and version that the ``runner`` of a record states.

        A trial that ended in an ``error`` may have ended before it knew both, so there only what it
        states is compared.
        """
        if self.reported is None:
            return True
        stated = (runner["model"], runner["version"])
        return all(
            now == before or (error and now is None)
            for now, before in zip(stated, self.reported, strict=True)
        )


@dataclass(frozen=True)
class _Record:
    """What counts of a record."""

    order: tuple[datetime, str, int, str]
    """When it started, and then its folder, number and file: many may start within a second."""
    tried: tuple[str, str, str | None]
    """The hashes of task and setup, and the operator."""
    runner: tuple[object, object]
    """Its name and settings."""
    reported: tuple[str | None, str | None]
    """The model and version."""
    filed: Filed


def earlier_trials(
    records: Path, tried: Collection[Tried], runner: Runner, redactor: Redactor
) -> Earlier:
    """Return the trials below the folder of all records that count again.

    These are the ones that passed or failed with the same task, setup, operator, runner and
    settings. Which model and version would answer today is not known before a trial, so the one
    that started last decides: only those with the same two count.

    Where the redactor alters the task or the settings, none count: a record shows only what is
    left, so an edit of the hidden part would go unseen.

    Args:
        records: The folder of all records, which need not exist.
        tried: What is going to be tried.
        runner: What is going to drive the agent.
        redactor: Hides what it would hide in a record of today, whose hashes cover the result.
    """
    ours = runner_fields(runner.name, runner.settings, Session(), redactor)
    hashes = {}
    if ours["settings"] == dict(runner.settings):
        for task in {item.task for item in tried}:
            fields = task_fields(task, redactor)
            if _is_whole(task, fields):
                hashes[task] = fields["hash"]
    wanted = {
        (hashes[item.task], item.setup_hash, item.operator): item
        for item in tried
        if item.task in hashes
    }
    found: list[_Record] = []
    skipped = 0
    for folder, file in record_files(records):
        try:
            record = _read(folder, file)
        except (BlackTempleError, OSError, ValueError, RecursionError):
            skipped += 1
            continue
        if (
            record.tried in wanted
            and record.runner == (ours["name"], ours["settings"])
            and record.filed.outcome is not Outcome.ERROR  # a repaired harness gets another chance
        ):
            found.append(record)
    found.sort(key=lambda record: record.order)
    trials: dict[Tried, list[Filed]] = {}
    taken: set[str] = set()
    for record in found:
        # A copy of a record, as in a copied folder, is no second trial.
        if record.reported == found[-1].reported and record.filed.sha256 not in taken:
            taken.add(record.filed.sha256)
            trials.setdefault(wanted[record.tried], []).append(record.filed)
    return Earlier(trials, found[-1].reported if found else None, skipped)


def _is_whole(task: Task, fields: Mapping[str, object]) -> bool:
    """Return whether the redaction has left every text of a task in its ``fields`` as it was."""
    texts = (task.name, task.prompt, [judge.settings() for judge in task.judges])
    return texts == (fields["name"], fields["prompt"], fields["judges"])


def record_files(records: Path) -> Iterator[tuple[str, os.DirEntry[str]]]:
    """Yield what may be a record, with the name of its run's folder; no link leads to one."""
    for folder in _listing(records):
        if folder.is_dir(follow_symlinks=False):
            for file in _listing(Path(folder)):
                if file.name.endswith(".json") and file.name != MANIFEST:
                    yield folder.name, file


def _listing(folder: Path) -> list[os.DirEntry[str]]:
    try:
        if is_junction(folder):
            return []
        with os.scandir(folder) as entries:
            return list(entries)
    except OSError:  # most likely there is none yet
        return []


def _read(folder: str, file: os.DirEntry[str]) -> _Record:
    """Return what counts of a record.

    Raises:
        BlackTempleError: It is no record of this version, or a field is missing or wrong.
        OSError: It cannot be read.
        ValueError: It is not UTF-8, or the start is no time.
        RecursionError: A field nobody knows is nested too deeply to hash.
    """
    content = read_file(file, file.name)
    record = Table(read_record(content.decode("utf-8"), file.name))
    task, runner = _hashed(record, "task"), _hashed(record, "runner")
    variant = record.table("variant", required=True) if "variant" in record else None
    started = datetime.strptime(record.text("started"), STARTED).replace(tzinfo=UTC)
    outcome = Outcome(record.table("judgement").choice("outcome", tuple(Outcome)))
    return _Record(
        order=(started, folder, record.whole("trial"), file.name),
        tried=(
            Table(task).text("hash"),
            record.table("setup", required=True).text("hash"),
            variant.text("operator") if variant else None,
        ),
        runner=(Table(runner).text("name"), Table(runner).values("settings")),
        reported=(_text_or_null(runner, "model"), _text_or_null(runner, "version")),
        filed=Filed(outcome, f"{folder}/{file.name}", file_hash(content)),
    )


def _hashed(record: Table, key: str) -> Mapping[str, object]:
    """Return a part of a record whose hash fits its other fields, as it does unless edited."""
    fields = record.values(key)
    if not fits_hash(fields):
        error = record.error(key, "does not fit its hash")
        raise error
    return fields


def _text_or_null(fields: Mapping[str, object], key: str) -> str | None:
    return None if fields.get(key, "") is None else Table(fields).text(key)
