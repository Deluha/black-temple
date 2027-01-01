"""``black-temple verify``: whether the records of a run agree, or one record with itself."""

from __future__ import annotations

import stat
from pathlib import Path
from typing import TYPE_CHECKING

from black_temple._attest import check_record, check_run
from black_temple._console import Line, Style
from black_temple._errors import reason
from black_temple._exit_codes import ExitCode
from black_temple._findings import shorten
from black_temple._record import RecordError
from black_temple._redact import Secrets
from black_temple._text import count

if TYPE_CHECKING:
    import argparse
    from collections.abc import Iterator, Sequence

    from black_temple._attest import Checked, Fault
    from black_temple._console import Console

_LISTED = 20  # problems


def run_verification(arguments: argparse.Namespace, console: Console) -> ExitCode:
    """Check the records of a run, or one record, and print what does not agree.

    Raises:
        RecordError: The path is neither a record nor the folder of a run that has a manifest.
    """
    path = Path(arguments.path)
    try:
        is_run = stat.S_ISDIR(path.stat().st_mode)
    except OSError as err:
        message = f"{path} cannot be read: {reason(err)}. Name the folder of a run, or one record."
        raise RecordError(message) from err
    checked = (check_run if is_run else check_record)(path, arguments.hash)
    if not arguments.quiet:
        console.banner("Reliquary of Souls", "the records")
    console.lines(_problems(checked.faults))
    if not arguments.quiet:
        console.lines(_summary(checked, is_run=is_run, compared=arguments.hash is not None))
    if any(not fault.checked for fault in checked.faults):
        return ExitCode.ERROR
    return ExitCode.FINDINGS if checked.faults else ExitCode.NOTHING


def _problems(faults: Sequence[Fault]) -> Iterator[Line]:
    show = Secrets().hide
    for fault in faults[:_LISTED]:
        # Only the name is hidden: after one like "token" the text would pass for its value.
        yield Line(f"{shorten(show(fault.name))}: {fault.text}", Style.ERROR)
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


def _counted(checked: Checked) -> str:
    problems = sum(fault.checked for fault in checked.faults)
    unchecked = len(checked.faults) - problems
    parts = [count(problems, "problem")] if problems else []
    if unchecked:
        parts.append(f"{count(unchecked, 'file')} could not be checked")
    records = f"{count(checked.records, 'record')}: " if checked.records else ""
    return f"{records}{', '.join(parts)}."
