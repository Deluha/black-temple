"""The manifest of a run, and the checks of ``verify`` (``docs/reference/record-format.md``)."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from black_temple._errors import reason
from black_temple._judge import Outcome
from black_temple._record import (
    RecordError,
    digest,
    fits_hash,
    read_file,
    read_record,
    record_text,
)
from black_temple._versions import RECORD_FORMAT_VERSION

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping
    from typing import NoReturn

MANIFEST = "manifest.json"
"""The name of the manifest in the folder of a run. No record has it: theirs end in a number."""

SHA256 = re.compile(r"[0-9a-f]{64}")
"""A hash as the manifest and the commands write it."""

_MAX_NAME = 255  # characters, the most that a file system takes


def file_hash(content: bytes) -> str:
    """Return the SHA-256 of a file with this content, as the manifest lists it."""
    return hashlib.sha256(content).hexdigest()


@dataclass
class Manifest:
    """The manifest of one run, made from what was written and never from the files read back.

    An agent may find the folder of the run and alter a file there. Its version must not get in.
    """

    _records: list[dict[str, str]] = field(default_factory=list, init=False)

    def add(self, name: str, text: str) -> str:
        """Add the record whose file has this ``name`` and ``text``, and return its hash."""
        found = file_hash(text.encode("utf-8"))
        self._records.append({"hash": found, "name": name})
        return found

    @property
    def text(self) -> str:
        """The text of its file."""
        return record_text({"records": self._records, "version": RECORD_FORMAT_VERSION})

    @property
    def hash(self) -> str:
        """The SHA-256 of its file."""
        # The output module writes this text as UTF-8 and leaves its newlines alone.
        return file_hash(self.text.encode("utf-8"))


class Fault(NamedTuple):
    """Why one file does not pass."""

    name: str
    """The name of the file, as it is: it may hold a secret or what cannot be printed."""
    text: str
    """What is wrong with the file, called "it"; nothing in it comes from the file."""
    checked: bool = True
    """False where the file could not be checked, so that nobody knows whether it is right."""


@dataclass(frozen=True)
class Checked:
    """What the check of a run or of one record has found."""

    faults: tuple[Fault, ...]
    records: int
    """How many records there should be; 0 where the manifest does not say."""
    hash: str | None
    """The SHA-256 of the manifest, or of the one record; None where it cannot be read, and for a
    report."""
    notes: tuple[Fault, ...] = ()
    """What a record of a report no longer shows, which is no fault."""


class _AmbiguousError(RecordError):
    """Two readers of the file may see two different records."""


def check_run(folder: Path, expected: str | None) -> Checked:
    """Check the records in the folder of a run against its manifest, and each against itself.

    Args:
        folder: The folder. No link in it is followed.
        expected: The SHA-256 the manifest should have; None where nobody kept it.

    Raises:
        RecordError: The folder cannot be read, or has no manifest.
    """
    try:
        with os.scandir(folder) as entries:
            # What the manifest names is looked up here, so it cannot lead out of the folder.
            files = {
                entry.name: Path(entry) if entry.is_file(follow_symlinks=False) else None
                for entry in entries
            }
    except OSError as err:
        message = f"{folder} cannot be read: {reason(err)}. Name the folder of a run."
        raise RecordError(message) from err
    manifest = files.get(MANIFEST)
    if manifest is None:
        message = (
            f"{folder} has no {MANIFEST}, so there is nothing to check its records against. It is "
            "not the folder of a run, the run ended early or is from before runs had one, or it "
            "was removed or replaced. Name the folder of one run, not the one that holds them all."
        )
        raise RecordError(message)
    faults: list[Fault] = []
    found = None
    try:
        content = read_content(manifest)
        found = file_hash(content)
        faults += _compared(MANIFEST, found, expected)
        listed = _listed(content)
    except RecordError as err:
        return Checked((*faults, Fault(MANIFEST, str(err), checked=False)), 0, found)
    for name, wanted in listed.items():
        if file := files.get(name):
            faults += _check_listed(file, wanted)
        else:
            text = "it is listed in the manifest, but there is no such file; a link does not count."
            faults.append(Fault(name, text))
    faults += [
        Fault(name, "it is not listed in the manifest.")
        for name in sorted(files)
        if name.endswith(".json") and name != MANIFEST and name not in listed
    ]
    return Checked(tuple(faults), len(listed), found)


def check_record(file: Path, expected: str | None) -> Checked:
    """Check one record against itself.

    Args:
        file: The record, or a link to it.
        expected: The SHA-256 the file should have; None where nobody kept it.

    Raises:
        RecordError: It is the manifest of a run.
    """
    target = file.resolve()
    if target.name == MANIFEST:
        message = f"{file} is the manifest of a run, not a record. Name its folder instead."
        raise RecordError(message)
    try:
        content = read_content(target)
    except RecordError as err:
        return Checked((Fault(file.name, str(err), checked=False),), 1, None)
    found = file_hash(content)
    faults = [*_compared(file.name, found, expected), *_examine(file.name, content)]
    return Checked(tuple(faults), 1, found)


def _check_listed(file: Path, wanted: str) -> list[Fault]:
    try:
        content = read_content(file)
    except RecordError as err:
        return [Fault(file.name, str(err), checked=False)]
    return check_content(file.name, content, wanted, "the manifest lists")


def check_content(name: str, content: bytes, wanted: str, source: str) -> list[Fault]:
    """Check a record against itself and against the SHA-256 it is ``wanted`` to have.

    Args:
        name: What to call the file.
        content: What is in it.
        wanted: The hash.
        source: What the hash is from, as in "the one that the manifest lists".
    """
    faults = _examine(name, content)
    if file_hash(content) == wanted:
        return faults
    differs = Fault(name, f"its SHA-256 is not the one that {source}.")
    # That it cannot be checked any further matters no more: it is not what the run wrote.
    return [differs, *(fault for fault in faults if fault.checked)]


def _compared(name: str, found: str, expected: str | None) -> list[Fault]:
    if expected in {None, found}:
        return []
    return [Fault(name, "its SHA-256 is not the one given with --hash.")]


def read_content(file: Path) -> bytes:
    """Return the content of a file that a run or a command wrote.

    Raises:
        RecordError: It is a link, too large or cannot be read; the message calls it "it".
    """
    try:
        return read_file(file, "it")
    except OSError as err:
        message = f"it cannot be read: {reason(err)}."
        raise RecordError(message) from err


def _listed(content: bytes) -> dict[str, str]:
    """Return the names of the records in a manifest with their hashes.

    Raises:
        RecordError: It is not as a run writes it.
    """
    message = (
        "it is no manifest as a run writes it, so the records cannot be checked against it. "
        "Restore it from a copy, or check each record alone."
    )
    try:
        fields = load_strictly(content.decode("utf-8"))
    except (ValueError, RecursionError, _AmbiguousError):
        raise RecordError(message) from None  # the original error carries the whole text
    version = fields.get("version") if isinstance(fields, dict) else None
    if type(version) is int and version != RECORD_FORMAT_VERSION:
        message = (
            "it is a manifest of another version, and this release reads version "
            f"{RECORD_FORMAT_VERSION}. Use the release that wrote it."
        )
        raise RecordError(message)
    records = fields.get("records") if isinstance(fields, dict) else None
    if type(version) is not int or not isinstance(records, list) or not records:
        raise RecordError(message)
    listed: dict[str, str] = {}
    for item in records:
        name, wanted = (item.get("name"), item.get("hash")) if isinstance(item, dict) else ("", "")
        if (
            not isinstance(name, str)
            or not isinstance(wanted, str)
            or not 0 < len(name) <= _MAX_NAME
            or name in listed
            or not SHA256.fullmatch(wanted)
        ):
            raise RecordError(message)
        listed[name] = wanted
    return listed


def _examine(name: str, content: bytes) -> list[Fault]:
    """Return what is wrong within a record."""
    try:
        fields = read_record(content.decode("utf-8"), "it", load=load_strictly)
        faults = [Fault(name, text) for text in _inconsistencies(fields)]
    except _AmbiguousError as err:
        return [Fault(name, str(err))]
    except RecordError as err:
        return [Fault(name, str(err), checked=False)]
    except UnicodeDecodeError:
        return [Fault(name, "it is not UTF-8, so it is no record.", checked=False)]
    except RecursionError:
        return [Fault(name, "it is nested too deeply to be checked.", checked=False)]
    if _is_older(fields):
        text = "it is from before records had a hash and a chain, so it cannot be checked."
        faults.append(Fault(name, text, checked=False))
    return faults


def _inconsistencies(fields: Mapping[str, object]) -> Iterator[str]:
    """Yield what in a record does not fit the rest of it; a wrong type never does."""
    if "hash" in fields and not fits_hash(fields):
        yield "it does not fit its own hash."
    events = fields.get("events")
    if not isinstance(events, list):
        yield "it has no list of events."
    elif broken := _first_misfit(events):
        yield f"entry {broken} of its events does not fit what is before it."
    for key in ("task", "runner"):
        part = fields.get(key)
        if not isinstance(part, dict) or not fits_hash(part):
            yield f"its {key} does not fit its hash."
    judgement = fields.get("judgement")
    if not isinstance(judgement, dict) or not _follows(judgement):
        yield "its outcome is not the one its judges give."


def _first_misfit(events: list[object]) -> int | None:
    """Return the number of the first entry that does not follow the one before it, from 1."""
    previous = None
    for number, entry in enumerate(events, start=1):
        # An entry without the field is from before it existed, which is told apart later.
        if not isinstance(entry, dict) or entry.get("previous", previous) != previous:
            return number
        previous = digest(entry)
    return None


def _follows(judgement: Mapping[str, object]) -> bool:
    """Return whether the outcome is the one that the judges, or the reason of an error, give."""
    judges = judgement.get("judges")
    if not isinstance(judges, list):
        return False
    said = [judge.get("passed") if isinstance(judge, dict) else None for judge in judges]
    if not all(isinstance(passed, bool) for passed in said):
        return False
    outcome, cause = judgement.get("outcome"), judgement.get("reason")
    if not said:
        return outcome == Outcome.ERROR and isinstance(cause, str) and bool(cause)
    return outcome == (Outcome.PASSED if all(said) else Outcome.FAILED) and cause is None


def _is_older(fields: Mapping[str, object]) -> bool:
    events = fields.get("events")
    entries = events if isinstance(events, list) else []
    return "hash" not in fields or any(
        isinstance(entry, dict) and "previous" not in entry for entry in entries
    )


def load_strictly(text: str) -> object:
    """Return a JSON value that every reader sees alike.

    Raises:
        _AmbiguousError: A key is there twice, and some readers take the first and some the last; or
            a number is none in JSON or too large, and readers differ there as well.
        ValueError: It is no JSON.
        RecursionError: It is nested too deeply.
    """
    return json.loads(text, object_pairs_hook=_once, parse_constant=_no_number, parse_float=_finite)


def _once(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        message = "it has a field twice, so two readers may see two different records."
        raise _AmbiguousError(message)
    return fields


def _finite(text: str) -> float:
    number = float(text)
    return number if math.isfinite(number) else _no_number(text)


def _no_number(_text: str) -> NoReturn:
    message = "it has a number that JSON does not know or that is too large, as no run writes it."
    raise _AmbiguousError(message)
