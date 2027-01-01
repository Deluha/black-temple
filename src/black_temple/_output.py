"""Output: the only code that writes the files the user asked for."""

from __future__ import annotations

import contextlib
import secrets
import time
from dataclasses import dataclass
from datetime import UTC
from typing import TYPE_CHECKING

from black_temple._errors import BlackTempleError, reason

if TYPE_CHECKING:
    from datetime import datetime
    from pathlib import Path

_ATTEMPTS = 100
# Windows refuses to replace a file while another program, such as a virus scanner, reads it.
_REPLACE_ATTEMPTS = 10
_REPLACE_PAUSE = 0.1  # seconds


class OutputError(BlackTempleError):
    """A file or folder cannot be written."""


@dataclass(frozen=True)
class RunDirectory:
    """The folder that holds the records of one run."""

    path: Path

    @classmethod
    def create(cls, records: Path, started: datetime) -> RunDirectory:
        """Make a new folder for a run that ``started`` then, in the folder of all records.

        Where the folder of all records is missing it is made too, with a ``.gitignore`` that keeps
        it out of version control. In a folder that is there, that is the user's decision.

        Raises:
            OutputError: A folder or the ``.gitignore`` cannot be written.
        """
        if _make(records):
            try:
                _write(records / ".gitignore", "*\n")
            except OutputError:
                # Left there, it would pass for the user's own next time, and never get the file.
                with contextlib.suppress(OSError):
                    records.rmdir()
                raise
        moment = started.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        for _ in range(_ATTEMPTS):  # another run may have started in the same second
            path = records / f"{moment}-{secrets.token_hex(2)}"
            if _make(path):
                return cls(path)
        message = f"No free name for a new folder was found in {records}. Run again."
        raise OutputError(message)

    def write(self, name: str, text: str) -> Path:
        """Write a file into the folder, whole or not at all, and return its path.

        Raises:
            OutputError: The file cannot be written.
        """
        path = self.path / name
        _write(path, text)
        return path


def _make(folder: Path) -> bool:
    """Make a folder, and return whether it was missing."""
    try:
        folder.mkdir(parents=True)
    except FileExistsError as err:
        if folder.is_dir():
            return False
        message = (
            f"{folder} cannot be made: a file or a broken link is in its place. "
            "Remove it, or name another folder."
        )
        raise OutputError(message) from err
    except OSError as err:
        raise _failed(folder, err) from err
    return True


def _write(path: Path, text: str) -> None:
    # Under another name first, so that nobody finds half a file, also after a crash.
    unfinished = path.with_name(f".{path.name}.tmp")
    try:
        try:
            unfinished.write_text(text, encoding="utf-8", newline="\n")
            _replace(unfinished, path)
        finally:
            # Its own error would hide the first one, or an interrupt.
            with contextlib.suppress(OSError):
                unfinished.unlink()
    except OSError as err:
        raise _failed(path, err) from err


def _replace(unfinished: Path, path: Path) -> None:
    for _ in range(_REPLACE_ATTEMPTS - 1):
        try:
            unfinished.replace(path)
        except PermissionError:
            time.sleep(_REPLACE_PAUSE)
        else:
            return
    unfinished.replace(path)


def _failed(path: Path, err: OSError) -> OutputError:
    message = (
        f"{path} cannot be written: {reason(err)}. Check the folder and the space on the disk."
    )
    return OutputError(message)
