"""Console output: the only module through which a command uses the standard streams."""

from __future__ import annotations

import contextlib
import enum
import errno
import io
import os
import sys
from typing import TYPE_CHECKING, NamedTuple, TextIO

from black_temple._errors import BlackTempleError
from black_temple._text import printable

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

_RESET = "\x1b[0m"
# Windows reports a pipe closed by its reader as EINVAL.
_CLOSED_PIPE = frozenset({errno.EPIPE, errno.EINVAL})
_UNWRITABLE = "standard {} cannot be written to: {}. Send it to a terminal or a file and run again."


def wants_colour(argv: Sequence[str]) -> bool:
    """Return whether the arguments and the environment leave colour on, for help and reports alike.

    It takes the arguments as given, because ``--help`` is printed while they are parsed.
    """
    return not (
        "--no-color" in argv or os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb"
    )


class Style(enum.Enum):
    """The colour of a line, as the escape sequence that starts it."""

    ERROR = "\x1b[31m"
    NOTE = "\x1b[33m"


class Line(NamedTuple):
    """One line of a report; the style applies to all of it."""

    text: str
    style: Style | None = None


class Console:
    """Write reports to stdout and errors to stderr, with every text made safe to print."""

    def __init__(self, *, colour: bool) -> None:
        """Allow colour, which still appears only on an interactive terminal."""
        # Python sets a stream to None when its descriptor is closed at the start (">&-").
        self._interactive = sys.stdout is not None and sys.stdout.isatty()
        self._colour = colour and self._interactive
        self._gave_way = False

    def give_way(self) -> None:
        """Leave standard output to a ready text from now on: see ``announce`` and ``lines``.

        Raises:
            BlackTempleError: Standard output is closed.
        """
        _stdout()
        self._gave_way = True

    def banner(self, codename: str, subject: str) -> None:
        """Print the codename banner, on an interactive terminal only."""
        if self._interactive:  # and not given way, which ``lines`` heeds
            self.lines([Line(f"{codename}: {subject}")])

    def lines(self, report: Iterable[Line]) -> None:
        """Print a report to stdout in one go, or nothing once it gave way to a ready text.

        Raises:
            BlackTempleError: Standard output is closed or cannot be written to.
        """
        if not self._gave_way:
            stream = _stdout()
            _write(stream, "".join(f"{self._render(line)}\n" for line in report))

    def announce(self, report: Iterable[Line]) -> None:
        """Print what has to be said before anything is spent: once stdout gave way, to stderr.

        A reader of stdout that has gone away shows in ``unread``; one of stderr is an error.

        Raises:
            BlackTempleError: The stream it goes to is closed or cannot be written to.
        """
        if not self._gave_way:
            self.lines(report)
        elif lines := list(report):
            if sys.stderr is None:
                message = _UNWRITABLE.format("error", "it is closed")
                raise BlackTempleError(message)
            encoding = sys.stderr.encoding
            _write(sys.stderr, "".join(f"{_printable(line.text, encoding)}\n" for line in lines))
            if sys.stderr.closed:
                message = _UNWRITABLE.format("error", "its reader has gone away")
                raise BlackTempleError(message)

    def text(self, text: str) -> None:
        """Print a ready text of several lines to stdout, as it would be in a file.

        Of printable ASCII nothing is changed; anything else is made safe as in ``lines``.

        Raises:
            BlackTempleError: Standard output is closed or cannot be written to.
        """
        stream = _stdout()
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(newline="\n")  # on Windows too, so that it is the same as the file
        _write(stream, "\n".join(_printable(line, stream.encoding) for line in text.split("\n")))

    @property
    def unread(self) -> bool:
        """Whether the reader of the reports has gone away, as the last one has shown."""
        return sys.stdout is not None and sys.stdout.closed

    def error(self, message: str) -> None:
        """Print an error message to stderr; where that is impossible, the exit code has to do."""
        if sys.stderr is not None:
            with contextlib.suppress(BlackTempleError):
                _write(sys.stderr, f"black-temple: {_printable(message, sys.stderr.encoding)}\n")

    def _render(self, line: Line) -> str:
        # The colour codes come last, or they would be escaped as well.
        text = _printable(line.text, sys.stdout.encoding)
        return f"{line.style.value}{text}{_RESET}" if self._colour and line.style else text


def _stdout() -> TextIO:
    """Return standard output, or raise a ``BlackTempleError`` where it is closed."""
    if sys.stdout is None:
        message = _UNWRITABLE.format("output", "it is closed")
        raise BlackTempleError(message)
    return sys.stdout


def _printable(text: str, encoding: str) -> str:
    """Replace what could steer the terminal, or what ``encoding`` cannot hold, by its escape.

    Names and messages come from the setup under survey, which is untrusted.
    """
    return printable(text).encode(encoding, "backslashreplace").decode(encoding)


def _write(stream: TextIO, text: str) -> None:
    """Write and flush ``text``; a reader that has gone away (``| head``) is not an error."""
    if stream.closed:  # by an earlier call, which found the reader gone
        return
    try:
        stream.write(text)
        stream.flush()
    except OSError as err:
        # Left open, the stream would be flushed again at exit, which prints an error and
        # changes the exit code.
        with contextlib.suppress(OSError):
            stream.close()
        if err.errno not in _CLOSED_PIPE:
            name = "error" if stream is sys.stderr else "output"
            message = _UNWRITABLE.format(name, err.strerror)
            raise BlackTempleError(message) from err
