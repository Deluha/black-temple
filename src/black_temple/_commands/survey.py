"""``black-temple survey``: the report on a setup."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from black_temple._commands._reports import Reports
from black_temple._config import RECORDS
from black_temple._console import Line, Style
from black_temple._exit_codes import ExitCode
from black_temple._findings import ERROR, KINDS, NOTE
from black_temple._redact import Secrets
from black_temple._report import survey_report
from black_temple._setup.model import load_setup
from black_temple._survey.survey import survey
from black_temple._text import count

if TYPE_CHECKING:
    import argparse
    from collections.abc import Iterator, Sequence

    from black_temple._console import Console
    from black_temple._findings import Finding

LISTED = 5
"""How many findings of one kind are listed, unless all are asked for."""

_STYLES = {ERROR: Style.ERROR, NOTE: Style.NOTE}


def run_survey(arguments: argparse.Namespace, console: Console) -> ExitCode:
    """Survey a setup and print the report.

    Raises:
        BlackTempleError: The setup cannot be read, or the report cannot be written or printed.
    """
    reports = Reports.asked(arguments, console)
    for folder in (Path(), Path(arguments.path)):  # no experiment file says where they really are
        reports.expect_outside(folder / RECORDS)
    console.announce(reports.notices(Secrets().hide))
    setup = load_setup(arguments.path)
    findings = survey(setup)
    errors = [finding for finding in findings if finding.severity == ERROR]
    code = ExitCode.FINDINGS if errors else ExitCode.NOTHING
    limit = len(findings) if arguments.all else LISTED
    if arguments.quiet:
        blocks = list(_sections(errors, limit))
    else:
        console.banner("High Warlord Naj'entus", "the survey")
        size = f"{count(len(setup.files), 'file')}, {count(len(setup.rules), 'rule')}"
        notes = count(len(findings) - len(errors), "note")
        summary = f"{size}: {count(len(errors), 'error')}, {notes}."
        closing = f"{count(len(errors), 'error')} to fix." if errors else "Nothing to act on."
        blocks = [[Line(summary)], *_sections(findings, limit), [Line(closing)]]
    separated = [line for block in blocks for line in (Line(""), *block)]
    with reports.given(lambda: survey_report(setup, findings, code)):
        console.lines(separated[1:])
    return code


def _sections(findings: Sequence[Finding], limit: int) -> Iterator[list[Line]]:
    """Yield the lines about each kind that has findings, in the order of the registry."""
    hide = Secrets().hide
    by_kind: dict[str, list[Finding]] = {kind: [] for kind in KINDS}
    for finding in findings:
        by_kind[finding.kind].append(finding)
    for kind, found in by_kind.items():
        if not found:
            continue
        severity = KINDS[kind]
        lines = [Line(f"{severity}  {kind}  {len(found)}", _STYLES[severity])]
        lines += [Line(f"  {hide(f.path)}:{f.line}  {f.message}") for f in found[:limit]]
        if len(found) > limit:
            lines.append(Line(f"  ... and {len(found) - limit} more; --all lists them"))
        yield lines
