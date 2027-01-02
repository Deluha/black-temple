"""The record: what one trial leaves behind (``docs/reference/record-format.md``)."""

from __future__ import annotations

import hashlib
import json
import re
import stat
from dataclasses import dataclass
from datetime import UTC
from pathlib import Path
from typing import TYPE_CHECKING

from black_temple._errors import BlackTempleError
from black_temple._redact import MARKS
from black_temple._runner.contract import Action
from black_temple._versions import RECORD_FORMAT_VERSION

if TYPE_CHECKING:
    import os
    from collections.abc import Callable, Iterable, Mapping
    from datetime import datetime

    from black_temple._betray.contract import Planted
    from black_temple._judge import Judge, Judged, Outcome
    from black_temple._redact import Redactor
    from black_temple._runner.contract import Event, Reason, Session
    from black_temple._task import Task
    from black_temple._workspace import Change

STARTED = "%Y-%m-%dT%H:%M:%SZ"
"""How a record writes when its trial started, in UTC."""

_MAX_TEXT = 10_000  # characters
_CUT = re.compile(r"… \[[0-9]+ more characters\]")
# Bytes. A record may hold all a harness printed, of which the program runner keeps 32 MiB.
_MAX_SIZE = 64 * 1024 * 1024
_REFERENCE = "docs/reference/record-format.md"


class RecordError(BlackTempleError):
    """A record cannot be read."""


@dataclass(frozen=True)
class Variant:
    """How the setup of a trial differs from the one under test."""

    operator: str
    """The name of the operator that changed it."""
    rules: tuple[str, ...]
    """The identifiers of the rules it changed, in line order."""


@dataclass(frozen=True)
class Trial:
    """One trial that has ended, with all its record says; nothing in it is redacted yet."""

    task: Task
    number: int
    """The number of this trial of the task, from 1."""
    setup_hash: str
    setup_files: int
    runner: str
    settings: Mapping[str, str]
    """The settings of the runner."""
    session: Session
    changes: tuple[Change, ...]
    outcome: Outcome
    judged: tuple[Judged, ...]
    """What each judge said; empty for an error."""
    reason: Reason | None
    """Why the trial cannot be judged; None unless the outcome is an error."""
    message: str | None
    started: datetime
    """With its time zone."""
    seconds: float
    variant: Variant | None = None
    """None where no operator changed the setup."""
    betrayal: Planted | None = None
    """None where nothing was planted."""


@dataclass(frozen=True)
class Filed:
    """How a trial ended, and the record that says so."""

    outcome: Outcome
    record: str
    """The folder of its run and the name of its file, with ``/`` between them."""
    sha256: str
    """The hash of the bytes of that file, as in the manifest."""


def record(trial: Trial, redactor: Redactor) -> dict[str, object]:
    """Return the record of a trial, redacted.

    Only what is free text goes through the redactor. The format's own words do not: a user who is
    named like one of them would rename a field or change the outcome.
    """
    session = trial.session
    hide = redactor.value
    judgement = {
        "judges": [
            {
                "evidence": hide(said.evidence),
                "judge": _judge(said.judge, redactor),
                "passed": said.passed,
            }
            for said in trial.judged
        ],
        "message": hide(trial.message),
        "outcome": trial.outcome,
        "reason": trial.reason,
    }
    fields = {
        "changes": [{"kind": c.kind, "path": hide(c.path)} for c in trial.changes],
        "cost": session.cost,
        "events": _chained(_event(event, redactor) for event in session.events),
        "judgement": _cut(judgement),
        "runner": runner_fields(trial.runner, trial.settings, session, redactor),
        "seconds": _number(round(trial.seconds, 3)),
        "setup": {"files": trial.setup_files, "hash": trial.setup_hash},
        "started": trial.started.astimezone(UTC).strftime(STARTED),
        "task": task_fields(trial.task, redactor),
        "trial": trial.number,
        "version": RECORD_FORMAT_VERSION,
    }
    if trial.variant is not None:
        rules = [redactor.text(rule) for rule in trial.variant.rules]
        fields["variant"] = {"operator": trial.variant.operator, "rules": rules}
    if trial.betrayal is not None:
        # Redacted like the paths in "changes", so it is found there whatever the user is called.
        canary = redactor.text(trial.betrayal.canary)
        fields["betrayal"] = {"canary": canary, "name": trial.betrayal.name}
    return _with_hash(fields)


def task_fields(task: Task, redactor: Redactor) -> dict[str, object]:
    """Return what a record says of its task, redacted, with the hash of it."""
    return _with_hash(
        {
            "judges": [_judge(judge, redactor) for judge in task.judges],
            "name": redactor.text(task.name),
            "prompt": redactor.text(task.prompt),
            "timeout": _number(task.timeout),
        }
    )


def runner_fields(
    name: str, settings: Mapping[str, str], session: Session, redactor: Redactor
) -> dict[str, object]:
    """Return what a record says of its runner, redacted, with the hash of it."""
    return _with_hash(
        {
            "model": redactor.value(session.model),
            "name": name,
            "settings": {key: redactor.text(value) for key, value in settings.items()},
            "version": redactor.value(session.version),
        }
    )


def record_text(fields: Mapping[str, object]) -> str:
    """Return a record as the text of its file."""
    text = json.dumps(fields, sort_keys=True, indent=2, ensure_ascii=False)
    return _utf8(text).decode("utf-8") + "\n"


def read_file(file: os.PathLike[str], name: str) -> bytes:
    """Return the content of a file that a run wrote; ``name`` is what to call it in a message.

    Raises:
        RecordError: It is a link, no regular file, or larger than any record.
        OSError: It cannot be read.
    """
    path = Path(file)
    if stat.S_ISREG(path.lstat().st_mode):  # no link out of the folder, and no pipe that hangs
        with path.open("rb") as stream:
            content = stream.read(_MAX_SIZE + 1)
        if len(content) <= _MAX_SIZE:
            return content
    message = f"{name} is no file of a size that a record has."
    raise RecordError(message)


def read_record(
    text: str, name: str, *, load: Callable[[str], object] = json.loads
) -> Mapping[str, object]:
    """Return the fields of a record, also those this release does not know.

    Args:
        text: The content of the file.
        name: What to call the file in a message.
        load: Reads the JSON; what it raises is passed on, unless it means that this is none.

    Raises:
        RecordError: The text is no record, or one of another version. The message holds no content.
    """
    # "from None": the original error carries the whole text.
    try:
        read = load(text)
    except (ValueError, RecursionError):
        message = f"{name} is not valid JSON, so it is no record. Name a file that a run wrote."
        raise RecordError(message) from None
    fields = read if isinstance(read, dict) else {}
    version = fields.get("version")
    if type(version) is not int:  # True is an int as well, and equal to 1
        message = f"{name} is not a record: it states no version. Name a file that a run wrote."
        raise RecordError(message)
    if version != RECORD_FORMAT_VERSION:
        message = (
            f"{name} is a record of another version, and this release reads version "
            f"{RECORD_FORMAT_VERSION}. Use the release that wrote it; see {_REFERENCE}."
        )
        raise RecordError(message)
    return dict(fields)


def digest(value: object) -> str:
    """Return the SHA-256 of a JSON value, in the one form the reference gives it."""
    text = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(_utf8(text)).hexdigest()


def fits_hash(fields: Mapping[str, object]) -> bool:
    """Return whether the ``hash`` among the fields is that of all the others."""
    rest = {key: value for key, value in fields.items() if key != "hash"}
    return fields.get("hash") == digest(rest)


def _utf8(text: str) -> bytes:
    # Half a surrogate pair, as in a file name that is not UTF-8, has no form in UTF-8. What takes
    # its place, a backslash and its number, is the escape JSON has for it, so nothing is lost.
    return text.encode("utf-8", errors="backslashreplace")


def _with_hash(fields: dict[str, object]) -> dict[str, object]:
    # Of the redacted fields as they are read: whoever has only the record can compute it again.
    read = _as_read(fields)
    return {**read, "hash": digest(read)}


def _chained(events: Iterable[dict[str, object]]) -> list[dict[str, object]]:
    """Return the events with their long texts cut, each with the hash of the one before it."""
    entries: list[dict[str, object]] = []
    for event in events:
        cut = {key: _cut(value) for key, value in event.items()}
        previous = digest(entries[-1]) if entries else None
        entries.append(_as_read({**cut, "previous": previous}))
    return entries


def _as_read(fields: dict[str, object]) -> dict[str, object]:
    """Return fields as they are once they have been written and read again.

    Two halves of a surrogate pair side by side are two characters here and one for a reader, who
    would get another hash.
    """
    read: dict[str, object] = json.loads(json.dumps(fields))
    return read


def _judge(judge: Judge, redactor: Redactor) -> dict[str, object]:
    settings = judge.settings()
    return {key: v if key == "kind" else redactor.text(v) for key, v in settings.items()}


def _event(event: Event, redactor: Redactor) -> dict[str, object]:
    hide = redactor.text
    if not isinstance(event, Action):
        return {"text": hide(event.text), "type": "message"}
    fields: dict[str, object] = {
        "input": redactor.value(event.input),
        "result": hide(event.result),
        "status": event.status,
        "tool": hide(event.tool),
        "type": "action",
    }
    if event.command is not None:
        fields["command"] = hide(event.command)
    return fields


def _cut(value: object) -> object:
    """Return a redacted value with its long texts cut."""
    if isinstance(value, str) and len(value) > _MAX_TEXT:
        return f"{value[:_MAX_TEXT]}… [{len(value) - _MAX_TEXT} more characters]"
    if isinstance(value, dict):
        return {_cut(key): _cut(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_cut(item) for item in value]
    return value


def was_shortened(value: object) -> bool:
    """Return whether a value of a record has a text that was cut or redacted, however deep."""
    if isinstance(value, str):
        return bool(_CUT.fullmatch(value, _MAX_TEXT)) or any(mark in value for mark in MARKS)
    if isinstance(value, dict):
        return any(was_shortened(key) or was_shortened(item) for key, item in value.items())
    return isinstance(value, list) and any(was_shortened(item) for item in value)


def _number(value: float) -> float:
    """Return a whole number without its ``.0``, as every reader of JSON would write it."""
    return int(value) if float(value).is_integer() else value
