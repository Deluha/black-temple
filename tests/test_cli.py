"""The command line: arguments, report, exit codes and crashes."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from black_temple import __version__, _cli
from black_temple.__main__ import main
from black_temple._commands import survey
from black_temple._errors import SetupError
from black_temple._exit_codes import ExitCode
from black_temple._setup import hooks

if TYPE_CHECKING:
    from collections.abc import Callable

    Write = Callable[[dict[str, str]], None]

SECRET = "sk-hunter2"  # noqa: S105  # planted, to prove that no message repeats it
PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"
SEVEN_ERRORS = {"CLAUDE.md": "\n".join(f"- [x]({n}.md)" for n in range(1, 8)) + "\n- `n.md`"}


@pytest.fixture(autouse=True)
def _no_colour_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep argparse's own colours out, from Python 3.14 on; CI sets ``FORCE_COLOR``.

    Nor does the environment turn off those of the report.
    """
    monkeypatch.setenv("PYTHON_COLORS", "0")
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")


def test_the_whole_report(root: Path, write: Write, capsys: pytest.CaptureFixture[str]) -> None:
    write(SEVEN_ERRORS)
    write({"AGENTS.md": "", "x/CLAUDE.md": "[x](../CLAUDE.md#gone)"})
    assert main(["survey", str(root)]) == ExitCode.FINDINGS
    output = capsys.readouterr()
    assert (
        output.out
        == """\
3 files, 9 rules: 8 errors, 2 notes.

error  dead-link  7
  CLAUDE.md:1  the link to 1.md leads nowhere; fix the path or remove the link
  CLAUDE.md:2  the link to 2.md leads nowhere; fix the path or remove the link
  CLAUDE.md:3  the link to 3.md leads nowhere; fix the path or remove the link
  CLAUDE.md:4  the link to 4.md leads nowhere; fix the path or remove the link
  CLAUDE.md:5  the link to 5.md leads nowhere; fix the path or remove the link
  ... and 2 more; --all lists them

error  dead-anchor  1
  x/CLAUDE.md:1  the link to ../CLAUDE.md#gone names no heading there; fix the part after the #

note  unmatched-name  1
  CLAUDE.md:8  `n.md` matches no file; correct it if it should

note  not-loaded  1
  AGENTS.md:1  Claude Code reads the CLAUDE.md that applies here instead; import this file there, \
with @ and the path from there, or remove it

8 errors to fix.
"""
    )
    assert output.err == ""


def test_all_lists_every_finding(
    root: Path, write: Write, capsys: pytest.CaptureFixture[str]
) -> None:
    write(SEVEN_ERRORS)
    assert main(["survey", "--all", str(root)]) == ExitCode.FINDINGS
    output = capsys.readouterr().out
    assert "  CLAUDE.md:7  the link to 7.md" in output
    assert "more" not in output


def test_a_secret_in_the_name_of_a_folder_is_not_shown(
    root: Path, write: Write, capsys: pytest.CaptureFixture[str]
) -> None:
    write({f"{SECRET}hunter2hunter2/CLAUDE.md": "[x](gone.md)"})
    assert main(["survey", str(root)]) == 1
    printed = capsys.readouterr().out
    assert "[redacted]/CLAUDE.md:1  " in printed
    assert "hunter2" not in printed


def test_exactly_five_findings_are_all_listed(
    root: Path, write: Write, capsys: pytest.CaptureFixture[str]
) -> None:
    write({"CLAUDE.md": "\n".join(f"- [x]({n}.md)" for n in range(5))})
    main(["survey", str(root)])
    output = capsys.readouterr().out
    assert output.count("leads nowhere") == 5
    assert "more" not in output


def test_one_of_each_is_singular(
    root: Path, write: Write, capsys: pytest.CaptureFixture[str]
) -> None:
    write({"CLAUDE.md": "[x](a.md) `b.md`"})
    assert main(["survey", str(root)]) == ExitCode.FINDINGS
    lines = capsys.readouterr().out.splitlines()
    assert (lines[0], lines[-1]) == ("1 file, 1 rule: 1 error, 1 note.", "1 error to fix.")


def test_notes_alone_are_nothing_to_act_on(
    root: Path, write: Write, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    write({"CLAUDE.md": "`b.md`"})
    monkeypatch.chdir(root)
    assert main(["survey"]) == ExitCode.NOTHING
    lines = capsys.readouterr().out.splitlines()
    assert (lines[0], lines[-1]) == ("1 file, 1 rule: 0 errors, 1 note.", "Nothing to act on.")


@pytest.mark.parametrize("flag", ["-q", "--quiet"])
def test_quiet_prints_errors_only(
    root: Path, write: Write, capsys: pytest.CaptureFixture[str], flag: str
) -> None:
    write({"CLAUDE.md": "`b.md`"})
    assert main(["survey", flag, str(root)]) == ExitCode.NOTHING
    assert capsys.readouterr() == ("", "")
    write({"CLAUDE.md": "[x](a.md) `b.md`"})
    assert main(["survey", flag, str(root)]) == ExitCode.FINDINGS
    assert capsys.readouterr().out == (
        "error  dead-link  1\n"
        "  CLAUDE.md:1  the link to a.md leads nowhere; fix the path or remove the link\n"
    )


def test_a_terminal_gets_the_banner_and_colour(
    root: Path, write: Write, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    write({"CLAUDE.md": "[x](a.md) `b.md`"})
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    main(["survey", str(root)])
    coloured = capsys.readouterr().out
    assert coloured.startswith("High Warlord Naj'entus: the survey\n1 file, ")
    assert "\x1b[31merror  dead-link  1\x1b[0m\n" in coloured
    assert "\x1b[33mnote  unmatched-name  1\x1b[0m\n" in coloured
    main(["survey", "--no-color", str(root)])
    plain = capsys.readouterr().out
    assert plain.startswith("High Warlord Naj'entus: the survey\n")
    assert "\x1b" not in plain
    main(["survey", "--quiet", str(root)])
    assert capsys.readouterr().out.startswith("error  dead-link  1\n  CLAUDE.md:1  ")


@pytest.mark.parametrize(("name", "value"), [("NO_COLOR", "1"), ("TERM", "dumb")])
def test_the_environment_turns_the_colour_of_a_report_off(
    root: Path,
    write: Write,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    value: str,
) -> None:
    write({"CLAUDE.md": "[x](a.md)"})
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setenv(name, value)
    main(["survey", str(root)])
    output = capsys.readouterr().out
    assert output.startswith("High Warlord Naj'entus: the survey\n")
    assert "\x1b" not in output


def help_text(capsys: pytest.CaptureFixture[str], *arguments: str) -> str:
    with pytest.raises(SystemExit):
        main(arguments)
    return capsys.readouterr().out


@pytest.mark.parametrize("command", [[], ["survey"]])
def test_help_follows_the_same_colour_rule(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, command: list[str]
) -> None:
    monkeypatch.setenv("PYTHON_COLORS", "1")  # argparse would colour even without a terminal
    has_colour = "\x1b" in help_text(capsys, *command, "--help")
    assert has_colour == (sys.version_info >= (3, 14))
    assert "\x1b" not in help_text(capsys, *command, "--help", "--no-color")
    monkeypatch.setenv("TERM", "dumb")
    assert "\x1b" not in help_text(capsys, *command, "--help")
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setenv("NO_COLOR", "1")
    assert "\x1b" not in help_text(capsys, *command, "--help")


def test_the_arguments_of_the_process_decide_too(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTHON_COLORS", "1")
    monkeypatch.setattr(sys, "argv", ["black-temple", "survey", "--no-color", "--help"])
    with pytest.raises(SystemExit):
        main()
    assert "\x1b" not in capsys.readouterr().out


@pytest.mark.parametrize("path", ["absent", "CLAUDE.md", "empty"])
def test_a_path_without_a_setup_is_an_error(
    root: Path, write: Write, capsys: pytest.CaptureFixture[str], path: str
) -> None:
    write({"CLAUDE.md": "", "empty/README.md": ""})
    assert main(["survey", str(root / path)]) == ExitCode.ERROR
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err.startswith("black-temple: ")
    assert output.err.count("\n") == 1


@pytest.mark.parametrize(
    "arguments", [[], ["unknown"], ["survey", "--al"], ["--vers"], ["survey", "a", "b"]]
)
def test_a_usage_error_ends_the_program(
    capsys: pytest.CaptureFixture[str], arguments: list[str]
) -> None:
    with pytest.raises(SystemExit) as caught:
        main(arguments)
    assert caught.value.code == ExitCode.ERROR
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err.startswith("usage: black-temple")


@pytest.mark.parametrize(
    "hidden",
    [
        "hollow-sound-of-hooves",
        "hollow's sound",
        'hollow\'s "sound"',
        'hollow\\sound\'s "hooves"',
        'hollow\'s "sound"\x1b\xa0of hooves',
        "hollow-" * 20 + "sound",
    ],
)
@pytest.mark.parametrize(
    "before",
    [
        ["measure", "--operator", ""],
        ["measure", "--operator="],
        ["survey", "--quiet="],
        ["run", "file.toml", "--"],
        ["run", "file.toml", "--unknown="],
        ["run", "file.toml", ""],
        [""],
    ],
)
def test_a_secret_in_a_usage_error_is_never_shown(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    before: list[str],
    hidden: str,
) -> None:
    monkeypatch.setenv("SHADOWMOON_TOKEN", hidden)
    with pytest.raises(SystemExit) as caught:
        main([*before[:-1], before[-1] + hidden])
    assert caught.value.code == ExitCode.ERROR
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err.startswith("usage: black-temple")
    assert output.err.count("[redacted]") == 1
    assert "hollow" not in output.err
    assert "sound" not in output.err


def test_a_value_named_like_a_secret_is_hidden_in_a_usage_error(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        main(["run", "--api-key=hollow"])
    assert capsys.readouterr().err.endswith("unrecognized arguments: --api-key=[redacted]\n")


@pytest.mark.parametrize("given", ["it's", "a\\b", "'\\d'", "'a\nb'", "'\\U00110000'"])
def test_a_usage_error_shows_an_argument_without_a_secret_as_it_is(
    capsys: pytest.CaptureFixture[str], given: str
) -> None:
    with pytest.raises(SystemExit):
        main(["run", "file.toml", given])
    assert capsys.readouterr().err.endswith(f"unrecognized arguments: {given}\n")
    with pytest.raises(SystemExit):
        main(["measure", "--operator", given])
    assert f"invalid choice: {given!r} (choose from " in capsys.readouterr().err


@pytest.mark.parametrize(
    ("arguments", "start"),
    [
        (["--version"], f"black-temple {__version__}\n"),
        (["--help"], "usage: black-temple "),
        (["survey", "--help"], "usage: black-temple survey "),
    ],
)
def test_version_and_help_end_the_program(
    capsys: pytest.CaptureFixture[str], arguments: list[str], start: str
) -> None:
    with pytest.raises(SystemExit) as caught:
        main(arguments)
    assert caught.value.code == ExitCode.NOTHING
    assert capsys.readouterr().out.startswith(start)


def test_an_error_is_printed_with_its_notes(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_: str) -> None:
        error = SetupError("No space left.")
        error.add_note("The working copy x cannot be removed.")
        raise error

    monkeypatch.setattr(survey, "load_setup", fail)
    assert main(["survey"]) == ExitCode.ERROR
    assert capsys.readouterr().err == (
        "black-temple: No space left.\nblack-temple: The working copy x cannot be removed.\n"
    )


def test_a_crash_names_its_place_but_not_its_message(
    root: Path, write: Write, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def crash(_: str) -> None:
        raise KeyError(SECRET)

    write({"CLAUDE.md": "", ".claude/settings.json": "{}"})
    monkeypatch.setattr(hooks, "_parse", crash)
    assert main(["survey", str(root)]) == ExitCode.ERROR
    output = capsys.readouterr()
    assert output.out == ""
    assert "internal error: KeyError at black_temple/_setup/hooks.py:" in output.err
    assert _cli.ISSUES_URL in output.err
    assert SECRET not in output.err
    assert "Traceback" not in output.err


def test_a_crash_outside_the_package_has_no_place() -> None:
    assert "internal error: ValueError. " in _cli.crash_report(ValueError(SECRET))


def test_an_interrupt_is_left_to_python(monkeypatch: pytest.MonkeyPatch) -> None:
    def interrupt(_: str) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(survey, "load_setup", interrupt)
    with pytest.raises(KeyboardInterrupt):
        main(["survey"])


def test_the_project_declares_the_command_and_the_issues_page() -> None:
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]
    assert project["scripts"] == {"black-temple": "black_temple.__main__:main"}
    assert project["urls"]["Issues"] == _cli.ISSUES_URL


def test_the_module_runs_as_a_program(root: Path, write: Write) -> None:
    write({"CLAUDE.md": "[x](a.md)"})
    command = [sys.executable, "-m", "black_temple", "survey", "--quiet", str(root)]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    assert result.returncode == ExitCode.FINDINGS
    assert result.stdout.startswith("error  dead-link  1\n")
    assert result.stderr == ""


UNWRITABLE = "black-temple: standard output cannot be written to: "


def run_with_closed(descriptors: str, root: Path, *, shell: bool) -> tuple[int, str, str]:
    """Survey ``root`` with ``descriptors`` closed, by a shell or by the program itself."""
    if shell:
        closed = " ".join(f"{number}>&-" for number in descriptors)
        start = ["sh", "-c", f'exec "$0" "$@" {closed}', sys.executable, "-E", "-m", "black_temple"]
    else:
        closing = "; ".join(f"os.close({number})" for number in descriptors)
        program = "from black_temple.__main__ import main; sys.exit(main())"
        start = [sys.executable, "-E", "-c", f"import os, sys; {closing}; {program}"]
    command = [*start, "survey", str(root)]
    done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False)
    return done.returncode, done.stdout, done.stderr


@pytest.mark.parametrize(
    "shell",
    [
        False,
        pytest.param(
            True, marks=pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX shell")
        ),
    ],
)
def test_closed_streams_give_no_traceback(root: Path, write: Write, *, shell: bool) -> None:
    write({"CLAUDE.md": "[x](a.md)"})
    code, out, err = run_with_closed("1", root, shell=shell)
    assert (code, out, err.count("\n")) == (ExitCode.ERROR, "", 1)
    assert err.startswith(UNWRITABLE)
    code, out, err = run_with_closed("2", root, shell=shell)
    assert (code, err) == (ExitCode.FINDINGS, "")
    assert out.endswith("1 error to fix.\n")
    assert run_with_closed("12", root, shell=shell) == (ExitCode.ERROR, "", "")
    assert run_with_closed("2", root / "absent", shell=shell) == (ExitCode.ERROR, "", "")
