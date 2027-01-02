"""``black-temple verify``: whether records agree, and whether a report follows from its own."""

from __future__ import annotations

import stat
from pathlib import Path
from typing import TYPE_CHECKING

from black_temple._attest import check_record, check_run
from black_temple._config import RECORDS
from black_temple._console import Line, Style
from black_temple._errors import reason
from black_temple._exit_codes import ExitCode
from black_temple._findings import shorten
from black_temple._recheck import read_report, recheck
from black_temple._record import RecordError
from black_temple._redact import Secrets
from black_temple._summary import is_summary
from black_temple._text import count

if TYPE_CHECKING:
    import argparse
    from collections.abc import Iterator, Sequence

    from black_temple._attest import Checked, Fault
    from black_temple._console import Console
    from black_temple._recheck import Report

_LISTED = 20  # problems


def run_verification(arguments: argparse.Namespace, console: Console) -> ExitCode:
    """Check the records of a run, one record or a report, and print what does not agree.

    Raises:
        RecordError: The path is neither a record, a report nor the folder of a run that has a
            manifest, or a flag does not go with it.
    """
    path = Path(arguments.path)
    try:
        is_run = stat.S_ISDIR(path.stat().st_mode)
    except OSError as err:
        message = (
            f"{path} cannot be read: {reason(err)}. Name the folder of a run, one record or a "
            "report."
        )
        raise RecordError(message) from err
    report = None if is_run else _report_in(path)
    _expect_flags(arguments, is_report=report is not None)
    if report is not None:
        checked = recheck(report, Path(RECORDS if arguments.records is None else arguments.records))
        subject, summary = "the report", _report_summary(checked)
    else:
        checked = (check_run if is_run else check_record)(path, arguments.hash)
        subject = "the records"
        summary = _summary(checked, is_run=is_run, compared=arguments.hash is not None)
    if not arguments.quiet:
        console.banner("Reliquary of Souls", subject)
    console.lines(_problems(checked.faults, Style.ERROR))
    if not arguments.quiet:
        console.lines(_problems(checked.notes, Style.NOTE))
        console.lines(summary)
    if any(not fault.checked for fault in checked.faults):
        return ExitCode.ERROR
    return ExitCode.FINDINGS if checked.faults else ExitCode.NOTHING


def _report_in(file: Path) -> Report | None:
    """Return the report in a file, or None where it may be a record.

    Raises:
        RecordError: It is a report that cannot be checked, or only the summary of one.
    """
    report = read_report(file)
    if report is None and is_summary(file):
        message = (
            f"{file} is a summary for people, and verify checks the JSON report. Name that file, "
            "which ends in .json."
        )
        raise RecordError(message)
    return report


def _expect_flags(arguments: argparse.Namespace, *, is_report: bool) -> None:
    """Refuse a flag that would have no effect, which its user might not notice."""
    if is_report and arguments.hash is not None:
        message = (
            f"{arguments.path} is a report, and --hash is for records. Leave it out, or name the "
            "folder of a run."
        )
        raise RecordError(message)
    if not is_report and arguments.records is not None:
        message = f"{arguments.path} is not a report, and --records is for one. Leave it out."
        raise RecordError(message)


def _problems(faults: Sequence[Fault], style: Style) -> Iterator[Line]:
    show = Secrets().hide
    for fault in faults[:_LISTED]:
        # Only the name is hidden: after one like "token" the text would pass for its value.
        yield Line(f"{shorten(show(fault.name))}: {fault.text}", style)
    if len(faults) > _LISTED:
        yield Line(f"... and {len(faults) - _LISTED} more")


def _summary(checked: Checked, *, is_run: bool, compared: bool) -> Iterator[Line]:
    """Yield what it comes to, the hash to compare and, where all is well, what that proves."""
    if checked.faults:
        yield Line(_counted(checked))
    elif not is_run:
        yield Line("The record agrees with itself.")
    elif checked.records == 1:
        yield Line("1 record: it agrees with the manifest and with itself.")
    else:
        yield Line(f"{checked.records} records: they agree with the manifest and each with itself.")
    if checked.hash is not None:
        yield Line(f"{'Manifest' if is_run else 'Record'} hash: {checked.hash}")
    if checked.faults:
        return
    if compared:
        what = "none of these records was" if is_run else "the record was not"
        yield Line(f"This is the hash you gave, so {what} changed since it was printed.")
    else:
        what = "the records and the manifest were" if is_run else "the record and its hashes were"
        yield Line(f"Without --hash this does not show whether {what} changed together.")


def _report_summary(checked: Checked) -> Iterator[Line]:
    """Yield what it comes to and, where all is well, what that leaves open."""
    if checked.faults:
        yield Line(_counted(checked))
    elif not checked.records:
        yield Line("The report names no records, so there is nothing to check it against.")
        yield Line("Its form is right, and its exit code follows from its findings.")
    else:
        records = count(checked.records, "record")
        yield Line(f"{records}: the report agrees, and its findings follow.")
        yield Line("This does not show whether there were trials that the report does not name.")


def _counted(checked: Checked) -> str:
    problems = sum(fault.checked for fault in checked.faults)
    unchecked = len(checked.faults) - problems
    parts = [count(problems, "problem")] if problems else []
    if unchecked:
        parts.append(f"{count(unchecked, 'file')} could not be checked")
    records = f"{count(checked.records, 'record')}: " if checked.records else ""
    return f"{records}{', '.join(parts)}."
