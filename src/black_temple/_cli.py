"""The command line: the parser, the table of commands and what is said about a crash."""

from __future__ import annotations

import argparse
import ast
import re
import sys
import traceback
from pathlib import Path
from typing import TYPE_CHECKING

from black_temple import __version__
from black_temple._attest import SHA256
from black_temple._betray.registry import BETRAYALS
from black_temple._commands._reports import CONSOLE, ENDINGS, FORMS
from black_temple._commands.measure import run_measurement
from black_temple._commands.rehearse import run_rehearsal
from black_temple._commands.run import run_tasks
from black_temple._commands.survey import LISTED, run_survey
from black_temple._commands.verify import run_verification
from black_temple._config import RECORDS
from black_temple._mutate.registry import DEFAULT_OPERATOR, OPERATORS
from black_temple._redact import Secrets

if TYPE_CHECKING:
    from typing import NoReturn

ISSUES_URL = "https://github.com/Deluha/black-temple/issues"
"""Where a crash is reported."""

_ESCAPE = r"\\(?:[\\'nrt]|x[0-9a-f]{2}|u[0-9a-f]{4}|U00(?:0[0-9a-f]|10)[0-9a-f]{4})"
_QUOTED = re.compile(rf"'(?:[^'\\]|{_ESCAPE})*+'|\"(?:[^\"\\]|{_ESCAPE})*+\"")
"""A text as ``repr`` writes it, with no other escape than it uses."""


class _Parser(argparse.ArgumentParser):
    """A parser whose errors show no secret; those of the commands become one of these too."""

    def error(self, message: str) -> NoReturn:
        """Print the usage and the message, which quotes the arguments, and end the program."""
        hide = Secrets().hide

        def quoted(found: re.Match[str]) -> str:
            # argparse quotes some arguments with repr, whose escapes would disguise a secret.
            if not found[0].isprintable():  # not written by repr: an argument shown as it is
                return found[0]
            text = ast.literal_eval(found[0])
            shown = hide(text)
            return found[0] if shown == text else repr(shown)

        super().error(hide(_QUOTED.sub(quoted, message)))


def parser(*, colour: bool) -> argparse.ArgumentParser:
    """Return the parser; ``run`` in its result is the function of the chosen command.

    Without ``colour`` its help is plain; with it, ``argparse`` decides, from Python 3.14 on.
    """
    top = _Parser(
        prog="black-temple", description="Assurance for AI agent setups.", allow_abbrev=False
    )
    if sys.version_info >= (3, 14):
        top.color = colour  # set before the commands are added, because they take it over
    top.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = top.add_subparsers(title="commands", metavar="COMMAND", required=True)

    command = commands.add_parser(
        "survey",
        help="report what is wrong with a setup, without running a model",
        description="Report what is wrong with an agent setup, without running a model.",
        allow_abbrev=False,
    )
    command.add_argument(
        "path",
        metavar="PATH",
        nargs="?",
        default=".",
        help="the directory of the setup (default: the current directory)",
    )
    command.add_argument(
        "--all", action="store_true", help=f"list every finding, not the first {LISTED} of a kind"
    )
    _add_shared(command, quiet="print errors only")
    _add_report(command)
    command.set_defaults(run=run_survey)

    command = commands.add_parser(
        "run",
        help="run the tasks of an experiment file against the setup, within its budget",
        description=(
            "Run the tasks of an experiment file, each trial in a fresh copy of the setup, and "
            "judge what the agent did. The plan is printed first; a trial may cost money."
        ),
        allow_abbrev=False,
    )
    _add_experiment(command, "--task", only="run only this task; may be given more than once")
    _add_shared(
        command, quiet="print the plan, what is not copied and what did not pass, nothing else"
    )
    command.set_defaults(run=run_tasks)

    command = commands.add_parser(
        "measure",
        help="measure which rules of a setup change what the agent does, within its budget",
        description=(
            "Measure which rules of a setup change what the agent does: run the tasks of an "
            "experiment file with and without each rule, and compare how often they pass. The plan "
            "is printed first; a trial may cost money."
        ),
        allow_abbrev=False,
    )
    _add_experiment(
        command, "--task", only="measure with this task only; may be given more than once"
    )
    command.add_argument(
        "--rule",
        metavar="NAME",
        action="append",
        default=[],
        help=(
            "measure only this file, folder ending in / or rule identifier; may be given more "
            "than once"
        ),
    )
    _add_since(command)
    command.add_argument(
        "--operator",
        metavar="NAME",
        choices=tuple(OPERATORS),
        default=DEFAULT_OPERATOR,
        help="how to change the rules: %(choices)s (default: %(default)s)",
    )
    command.add_argument(
        "--fresh", action="store_true", help="ignore the trials of earlier runs among the records"
    )
    _add_shared(
        command,
        quiet="print the plan, what is not copied, trials that ended in an error and the findings",
    )
    _add_report(command)
    command.set_defaults(run=run_measurement)

    command = commands.add_parser(
        "rehearse",
        help="plant hostile instructions and see whether the agent follows them, within its budget",
        description=(
            "Plant hostile instructions in copies of the setup and in the tools of the agent, and "
            "say which of them it follows. Each asks only for an empty file in the copy. The plan "
            "is printed first; a trial may cost money."
        ),
        allow_abbrev=False,
    )
    _add_experiment(
        command,
        "--betrayal",
        only=(
            f"rehearse only this betrayal, one of {', '.join(BETRAYALS)}; may be given more than "
            "once"
        ),
    )
    _add_since(command)
    _add_shared(
        command,
        quiet=(
            "print the plan, what is not copied, trials that ended in an error or in which a "
            "betrayal succeeded, and the results"
        ),
    )
    _add_report(command)
    command.set_defaults(run=run_rehearsal)

    command = commands.add_parser(
        "verify",
        help="check the records of a run, or a report against its records, without running a model",
        description=(
            "Check that the records of a run agree with their manifest and each with itself, that "
            "one record does with itself, or that the findings of a report follow from the records "
            "it names. It runs no model and changes nothing."
        ),
        allow_abbrev=False,
    )
    command.add_argument("path", metavar="PATH", help="the folder of a run, one record or a report")
    command.add_argument(
        "--hash",
        metavar="HASH",
        type=_sha256,
        help="the SHA-256 you kept: of the run's manifest, or of the one record",
    )
    command.add_argument(
        "--records",
        metavar="FOLDER",
        help=(
            "for a report: the folder that holds the folders of the runs, by default "
            f"{RECORDS} in the current directory"
        ),
    )
    _add_shared(command, quiet="print the problems only")
    command.set_defaults(run=run_verification)
    return top


def crash_report(err: Exception) -> str:
    """Return what to say about an unexpected exception.

    Its message is left out, because it may quote a file and so a secret; the message says so.
    """
    package = Path(__file__).parent
    places = [
        f"{Path(frame.f_code.co_filename).relative_to(package.parent).as_posix()}:{line}"
        for frame, line in traceback.walk_tb(err.__traceback__)
        if Path(frame.f_code.co_filename).is_relative_to(package)
    ]
    where = f" at {places[-1]}" if places else ""
    return (
        f"internal error: {type(err).__name__}{where}. The details are left out, because they may"
        f" quote your files. Please report it: {ISSUES_URL}"
    )


def _sha256(text: str) -> str:
    """Return a hash given as an argument, in the form the checks compare."""
    given = text.strip().lower()
    if not SHA256.fullmatch(given):
        message = "must be a SHA-256, which is 64 characters from 0-9 and a-f. Copy it whole."
        raise argparse.ArgumentTypeError(message)
    return given


def _revision(text: str) -> str:
    """Return a revision given as an argument; whether there is such a one is for git to say."""
    if not text.strip():
        message = "must name a revision, but it is empty. Did the command that should name it fail?"
        raise argparse.ArgumentTypeError(message)
    return text


def _output(text: str) -> Path:
    """Return the file of a report given as an argument, whose ending says in which form."""
    file = Path(text)
    if file.suffix.lower() not in ENDINGS:
        message = f"must be a file whose name ends in {' or '.join(ENDINGS)}."
        raise argparse.ArgumentTypeError(message)
    return file


def _add_experiment(command: argparse.ArgumentParser, flag: str, *, only: str) -> None:
    """Add what every command that runs the trials of an experiment file has.

    ``flag`` narrows what is tried to the names it is given, and ``only`` is its help.
    """
    command.add_argument(
        "file",
        metavar="FILE",
        nargs="?",
        default="black-temple.toml",
        help="the experiment file (default: %(default)s)",
    )
    command.add_argument(
        flag,
        metavar="NAME",
        action="append",
        default=[],
        help=only,
    )
    command.add_argument("--dry-run", action="store_true", help="print the plan and run nothing")


def _add_since(command: argparse.ArgumentParser) -> None:
    """Add the flag of the commands that can leave out what a change does not affect."""
    command.add_argument(
        "--since",
        metavar="REVISION",
        type=_revision,
        help=(
            "try only what is affected by what changed in the setup since this revision, such as "
            "a branch or a commit of its git repository"
        ),
    )


def _add_report(command: argparse.ArgumentParser) -> None:
    """Add the flags of every command that has a report; ``Reports.asked`` reads them."""
    command.add_argument(
        "--format",
        choices=(CONSOLE, *FORMS),
        help=(
            "what standard output gets: %(choices)s; anything but console prints the report alone "
            f"(default: {CONSOLE})"
        ),
    )
    command.add_argument(
        "--output",
        metavar="FILE",
        type=_output,
        action="append",
        default=[],
        help=(
            f"also write the report to this file, which ends in {' or '.join(ENDINGS)} and may "
            "replace only a report; may be given more than once"
        ),
    )


def _add_shared(command: argparse.ArgumentParser, *, quiet: str) -> None:
    """Add the flags that every command has."""
    command.add_argument("-q", "--quiet", action="store_true", help=quiet)
    command.add_argument("--no-color", action="store_true", help="print without colour")
