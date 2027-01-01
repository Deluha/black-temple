"""Output: the only code that writes the files the user asked for."""

from __future__ import annotations

import contextlib
import secrets
import stat
import time
from dataclasses import dataclass
from datetime import UTC
from typing import TYPE_CHECKING

from black_temple._errors import BlackTempleError, reason

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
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


def expect_place(file: Path, is_report: Callable[[Path], bool]) -> bool:
    """Refuse a place where no report can be written, or where one would destroy something else.

    Args:
        file: Where the report is to go.
        is_report: Tells whether a file that is there already is a report, which may be replaced.

    Returns:
        Whether a report is there already.

    Raises:
        OutputError: The folder is missing or cannot be written to, or something else than a
            report that may be changed is there.
    """
    mode = None
    try:
        if not file.parent.is_dir():
            message = (
                f"{file} cannot be written: its folder is missing. Make it, or name another file."
            )
            raise OutputError(message)
        with contextlib.suppress(FileNotFoundError):
            mode = file.lstat().st_mode
    except OSError as err:
        raise _failed(file, err) from err
    if mode is not None:
        problem = None
        if not stat.S_ISREG(mode):
            problem = "a folder, a link or a device is there"
        elif not is_report(file):
            problem = "the file there is no report that this release knows, so it is kept"
        elif not mode & stat.S_IWUSR:
            problem = "the report there is read-only"
        if problem:
            message = f"{file} cannot be written: {problem}. Name another file."
            raise OutputError(message)
    with _unfinished(file):  # the one sure way to learn whether the folder can be written to
        pass
    return mode is not None


def write_report(
    file: Path, text: str, is_report: Callable[[Path], bool], *, replace: bool
) -> None:
    """Write a report, whole or not at all, where ``expect_place`` still allows it.

    Args:
        file: Where the report goes.
        text: What to write.
        is_report: As for ``expect_place``.
        replace: Whether a report that is there may be replaced, because this was announced.

    Raises:
        OutputError: The place is no longer allowed, or the file cannot be written.
    """
    if expect_place(file, is_report) and not replace:
        message = (
            f"{file} cannot be written: a report that was not there at the start is there now, so "
            "it is kept. Name another file."
        )
        raise OutputError(message)
    _write(file, text)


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
    with _unfinished(path) as unfinished:
        unfinished.write_text(text, encoding="utf-8", newline="\n")
        _replace(unfinished, path)


@contextlib.contextmanager
def _unfinished(path: Path) -> Iterator[Path]:
    """Make an empty file beside ``path`` and remove it at the end, if it is still there.

    Raises:
        OutputError: It cannot be made, or what is done with it fails; the message names ``path``.
    """
    unfinished = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    try:
        unfinished.open("x", encoding="utf-8").close()  # never a file that is there already
        try:
            yield unfinished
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
