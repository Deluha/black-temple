"""The command line: the parser, the table of commands and what each command prints."""

from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path
from typing import TYPE_CHECKING

from black_temple import __version__
from black_temple._console import Line, Style
from black_temple._exit_codes import ExitCode
from black_temple._findings import ERROR, KINDS, NOTE
from black_temple._setup.model import load_setup
from black_temple._survey.survey import survey

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from black_temple._console import Console
    from black_temple._findings import Finding

ISSUES_URL = "https://github.com/Deluha/black-temple/issues"
"""Where a crash is reported."""

_STYLES = {ERROR: Style.ERROR, NOTE: Style.NOTE}
_LISTED = 5  # findings of one kind, unless --all


def parser(*, colour: bool) -> argparse.ArgumentParser:
    """Return the parser; ``run`` in its result is the function of the chosen command.

    Without ``colour`` its help is plain; with it, ``argparse`` decides, from Python 3.14 on.
    """
    top = argparse.ArgumentParser(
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
        "--all", action="store_true", help=f"list every finding, not the first {_LISTED} of a kind"
    )
    command.add_argument("-q", "--quiet", action="store_true", help="print errors only")
    command.add_argument("--no-color", action="store_true", help="print without colour")
    command.set_defaults(run=run_survey)
    return top


def run_survey(arguments: argparse.Namespace, console: Console) -> ExitCode:
    """Survey a setup and print the report."""
    setup = load_setup(arguments.path)
    findings = survey(setup)
    errors = [finding for finding in findings if finding.severity == ERROR]
    limit = len(findings) if arguments.all else _LISTED
    if arguments.quiet:
        blocks = list(_sections(errors, limit))
    else:
        console.banner("High Warlord Naj'entus", "the survey")
        size = f"{_count(len(setup.files), 'file')}, {_count(len(setup.rules), 'rule')}"
        notes = _count(len(findings) - len(errors), "note")
        summary = f"{size}: {_count(len(errors), 'error')}, {notes}."
        closing = f"{_count(len(errors), 'error')} to fix." if errors else "Nothing to act on."
        blocks = [[Line(summary)], *_sections(findings, limit), [Line(closing)]]
    separated = [line for block in blocks for line in (Line(""), *block)]
    console.lines(separated[1:])
    return ExitCode.FINDINGS if errors else ExitCode.NOTHING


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


def _sections(findings: Sequence[Finding], limit: int) -> Iterator[list[Line]]:
    """Yield the lines about each kind that has findings, in the order of the registry."""
    by_kind: dict[str, list[Finding]] = {kind: [] for kind in KINDS}
    for finding in findings:
        by_kind[finding.kind].append(finding)
    for kind, found in by_kind.items():
        if not found:
            continue
        severity = KINDS[kind]
        lines = [Line(f"{severity}  {kind}  {len(found)}", _STYLES[severity])]
        lines += [Line(f"  {f.path}:{f.line}  {f.message}") for f in found[:limit]]
        if len(found) > limit:
            lines.append(Line(f"  ... and {len(found) - limit} more; --all lists them"))
        yield lines


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"
