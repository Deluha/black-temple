"""Console output: safe text, colour only on a terminal, a closed pipe."""

from __future__ import annotations

import errno
import io
import os
import subprocess
import sys

import pytest

from black_temple._console import Console, Line, Style, wants_colour
from black_temple._errors import BlackTempleError

REPORT = [Line("broken", Style.ERROR), Line("odd", Style.NOTE), Line("plain")]


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("\x1b[2Jgone", r"\x1b[2Jgone"),
        ("\x9b2Jgone", r"\x9b2Jgone"),
        ("one\r\ntwo", r"one\r\ntwo"),
        ("one\u2028two", r"one\u2028two"),
        ("a\u202eb\u2066c", r"a\u202eb\u2066c"),
        ("lone \udc80", r"lone \udc80"),
        ("naïve 模型 🗡", "naïve 模型 🗡"),
    ],
)
def test_text_is_made_safe(text: str, shown: str, capsys: pytest.CaptureFixture[str]) -> None:
    console = Console(colour=True)
    console.lines([Line(text)])
    console.error(text)
    assert capsys.readouterr() == (f"{shown}\n", f"black-temple: {shown}\n")


@pytest.mark.parametrize("name", ["stdout", "stderr"])
def test_a_character_the_stream_cannot_encode_is_escaped(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = io.BytesIO()
    monkeypatch.setattr(sys, name, io.TextIOWrapper(raw, encoding="cp1252", newline="\n"))
    console = Console(colour=False)
    console.lines([Line("é 模")])
    console.error("é 模")
    assert raw.getvalue().removeprefix(b"black-temple: ") == b"\xe9 \\u6a21\n"


def test_a_terminal_gets_the_banner_and_colour(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    console = Console(colour=True)
    console.banner("Supremus", "the \x1b trial")
    console.lines(REPORT)
    assert capsys.readouterr().out == (
        "Supremus: the \\x1b trial\n\x1b[31mbroken\x1b[0m\n\x1b[33modd\x1b[0m\nplain\n"
    )


def test_colour_can_be_turned_off_on_a_terminal(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    Console(colour=False).lines(REPORT)
    assert capsys.readouterr().out == "broken\nodd\nplain\n"


@pytest.mark.parametrize(
    ("argv", "environment", "wanted"),
    [
        (["survey"], {}, True),
        (["survey"], {"NO_COLOR": "", "TERM": "xterm"}, True),
        (["survey", "--no-color", "--help"], {}, False),
        (["survey"], {"NO_COLOR": "0"}, False),
        (["survey"], {"TERM": "dumb"}, False),
    ],
    ids=["default", "empty", "flag", "no-color", "dumb"],
)
def test_who_turns_colour_off(
    argv: list[str], environment: dict[str, str], wanted: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("NO_COLOR", "TERM"):
        monkeypatch.delenv(name, raising=False)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    assert wants_colour(argv) is wanted


def test_anything_but_a_terminal_gets_plain_lines_only(capsys: pytest.CaptureFixture[str]) -> None:
    console = Console(colour=True)
    console.banner("Supremus", "the trial")
    console.lines(REPORT)
    assert capsys.readouterr().out == "broken\nodd\nplain\n"


def test_a_closed_pipe_is_silent_and_keeps_the_exit_code() -> None:
    script = (
        "from black_temple._console import Console, Line\n"
        "Console(colour=False).lines([Line('x')])\n"
        "raise SystemExit(1)\n"
    )
    reader, writer = os.pipe()
    os.close(reader)
    try:
        done = subprocess.run(
            # -E: PYTHONUNBUFFERED would hide the second flush, at interpreter exit.
            [sys.executable, "-E", "-c", script],
            stdout=writer,
            stderr=subprocess.PIPE,
            timeout=60,
            check=False,
        )
    finally:
        os.close(writer)
    assert (done.returncode, done.stderr) == (1, b"")


class FailingStream(io.StringIO):
    """A stream whose flush fails with ``code``."""

    encoding = "utf-8"

    def __init__(self, code: int) -> None:
        super().__init__()
        self.code = code

    def flush(self) -> None:
        raise OSError(self.code, os.strerror(self.code))


@pytest.mark.parametrize("code", [errno.EPIPE, errno.EINVAL])  # EINVAL: Windows
def test_the_stream_of_a_closed_pipe_is_closed(code: int, monkeypatch: pytest.MonkeyPatch) -> None:
    stream = FailingStream(code)
    monkeypatch.setattr(sys, "stdout", stream)
    console = Console(colour=False)
    console.lines([Line("x")])
    assert stream.closed
    assert console.unread
    console.lines([Line("more")])  # a command that prints again does not fail either


@pytest.mark.parametrize("code", [errno.ENOSPC, errno.EBADF])
def test_any_other_write_error_is_raised(code: int, monkeypatch: pytest.MonkeyPatch) -> None:
    stream = FailingStream(code)
    monkeypatch.setattr(sys, "stdout", stream)
    with pytest.raises(BlackTempleError, match=os.strerror(code)):
        Console(colour=False).lines([Line("x")])
    assert stream.closed


def test_a_stream_closed_from_the_start(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "stdout", None)
    console = Console(colour=True)
    console.banner("Supremus", "the trial")
    with pytest.raises(BlackTempleError, match="it is closed"):
        console.lines(REPORT)
    console.error("broken")
    assert capsys.readouterr().err == "black-temple: broken\n"
    monkeypatch.setattr(sys, "stderr", None)
    console.error("nobody can see this")


def test_an_error_that_cannot_be_printed_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    stream = FailingStream(errno.EBADF)
    monkeypatch.setattr(sys, "stderr", stream)
    Console(colour=False).error("x")
    assert stream.closed


def test_a_ready_text_is_printed_as_it_is_in_a_file(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = io.BytesIO()
    # As Windows has it where the output goes to a pipe.
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252", newline="\r\n"))
    Console(colour=True).text('{\n  "a": "\\u6a21"\n}\n')
    assert raw.getvalue() == b'{\n  "a": "\\u6a21"\n}\n'
    Console(colour=True).text("\x1b[2J 模\n")
    assert raw.getvalue().endswith(b"}\n\\x1b[2J \\u6a21\n")


def test_once_it_gave_way_only_the_ready_text_goes_to_standard_output(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    console = Console(colour=True)
    console.announce([Line("before")])
    console.give_way()
    console.banner("Supremus", "the trial")
    console.lines(REPORT)
    console.announce([Line("the \x1b plan", Style.NOTE)])
    console.text("{}\n")
    assert capsys.readouterr() == ("before\n{}\n", "the \\x1b plan\n")


def test_what_has_to_be_announced_is_never_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    console = Console(colour=False)
    console.give_way()
    monkeypatch.setattr(sys, "stderr", None)
    console.announce([])
    with pytest.raises(BlackTempleError, match="standard error cannot be written to: it is closed"):
        console.announce(REPORT)
    monkeypatch.setattr(sys, "stderr", FailingStream(errno.ENOSPC))
    with pytest.raises(BlackTempleError, match="standard error cannot be written to: No space"):
        console.announce(REPORT)
    # Nobody can have read it, and with what is spent in mind that is not silent as for a report.
    monkeypatch.setattr(sys, "stderr", FailingStream(errno.EPIPE))
    for _ in range(2):
        with pytest.raises(BlackTempleError, match="to: its reader has gone away"):
            console.announce(REPORT)
