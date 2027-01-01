"""Where a report goes: what every command with ``--format`` and ``--output`` does for them."""

from __future__ import annotations

import contextlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from black_temple._console import Line
from black_temple._errors import BlackTempleError
from black_temple._output import OutputError, expect_place, write_report
from black_temple._recheck import is_report
from black_temple._report import report_text
from black_temple._summary import is_summary, summary_text

if TYPE_CHECKING:
    import argparse
    from collections.abc import Callable, Iterator, Mapping

    from black_temple._commands._trials import Show
    from black_temple._console import Console

    Fields = Mapping[str, object]


@dataclass(frozen=True)
class Form:
    """A form that a report can have outside the console."""

    ending: str
    """How the name of a file in this form ends, in lower case."""
    text: Callable[[Fields], str]
    """Returns a report in this form."""
    is_report: Callable[[Path], bool]
    """Returns whether a file holds a report in this form, so that it may be replaced."""


CONSOLE = "console"
"""The format that is no ``Form``: the report for people, which each command prints itself."""

FORMS: Mapping[str, Form] = {
    "json": Form(".json", report_text, is_report),
    "markdown": Form(".md", summary_text, is_summary),
}
"""The forms by the name that ``--format`` takes."""

ENDINGS: Mapping[str, Form] = {form.ending: form for form in FORMS.values()}
"""The forms by the ending that ``--output`` takes."""


@dataclass(frozen=True)
class Reports:
    """Where the report of one command goes."""

    console: Console
    form: Form | None
    """What standard output gets; None for the console report."""
    files: tuple[Path, ...]
    """Each file once, also where it was named twice."""
    replaced: tuple[Path, ...]
    """Those of the files that hold a report already."""

    @classmethod
    def asked(cls, arguments: argparse.Namespace, console: Console) -> Reports:
        """Return where the arguments want the report; call it before anything is spent.

        Raises:
            BlackTempleError: It is a dry run, a file cannot be written or holds something else
                than a report, or standard output is needed and closed.
        """
        if getattr(arguments, "dry_run", False) and (arguments.format or arguments.output):
            message = (
                "a dry run has no report, so it takes neither --format nor --output. Leave them "
                "out, or leave out --dry-run."
            )
            raise BlackTempleError(message)
        # Every name is checked, also one of two for the same file: it may be a link.
        places = {
            os.path.normcase(os.path.realpath(file)): (
                file,
                expect_place(file, _form(file).is_report),
            )
            for file in arguments.output
        }
        files = tuple(file for file, _ in places.values())
        replaced = tuple(file for file, is_there in places.values() if is_there)
        form = FORMS.get(arguments.format)
        if form:
            console.give_way()
        return cls(console, form, files, replaced)

    def expect_outside(self, records: Path) -> None:
        """Refuse a file in the folder of the records, or one where that folder has to be.

        In the folder it would pass for a record.

        Raises:
            OutputError: There is one.
        """
        folder = Path(os.path.realpath(records))
        for file in self.files:
            place = Path(os.path.realpath(file))
            if place.is_relative_to(folder) or folder.is_relative_to(place):
                message = (
                    f"{file} would be in the way of the records in {records}. Name another file."
                )
                raise OutputError(message)

    def notices(self, show: Show) -> Iterator[Line]:
        """Yield what has to be announced: each report that will be replaced."""
        for file in self.replaced:
            yield Line(f"The report in {show(str(file))} will be replaced.")

    @contextlib.contextmanager
    def given(self, report: Callable[[], Fields], kept: str = "") -> Iterator[None]:
        """Write the report to its files; the caller then prints the console report.

        Neither is lost where the other fails: an error is raised only when both were tried.

        Args:
            report: Returns the report; called only where somebody wants it.
            kept: What to add to an error: what there is all the same.

        Raises:
            BlackTempleError: A file cannot be written, or standard output cannot.
        """
        fields = report() if self.form or self.files else {}
        failed: list[BlackTempleError] = []
        for file in self.files:
            form = _form(file)
            try:
                write_report(file, form.text(fields), form.is_report, replace=file in self.replaced)
            except OutputError as err:
                failed.append(err)
        try:
            yield
            if self.form:
                self.console.text(self.form.text(fields))
        except BlackTempleError as err:
            failed.append(err)
        if failed:
            error = BlackTempleError(f"{failed[0]}{kept}")
            for other in failed[1:]:
                error.add_note(str(other))
            raise error from failed[0]


def _form(file: Path) -> Form:
    return ENDINGS[file.suffix.lower()]
