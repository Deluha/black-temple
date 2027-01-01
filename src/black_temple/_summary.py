"""The summary: a report as Markdown for people, short enough for a comment on a pull request.

It is made from the fields of the report, whose texts are redacted, and from what this release says
of the betrayals. A text that somebody else can have written, such as a path, a heading or a
message, goes through ``_code``: GitHub then takes nothing in it for a mention, a link or markup.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from black_temple._attest import read_content
from black_temple._betray.registry import BETRAYALS
from black_temple._exit_codes import ExitCode
from black_temple._experiment import cannot_be_judged
from black_temple._findings import ERROR, KINDS, NO_ERRORS, NOTE, shorten, tally
from black_temple._judge import Outcome
from black_temple._measure import (
    NO_EFFECT,
    ONLY_TOGETHER,
    PICKED_LATER,
    matter_only_together,
    passed,
)
from black_temple._record import RecordError
from black_temple._rehearse import (
    Result,
    only_chosen,
    resisted_in,
    verdict_sentence,
    what_is_missing,
)
from black_temple._rehearse import Verdict as Preparedness
from black_temple._report import MEASUREMENT, NOT_TRIED, REHEARSAL, SURVEY, why_not_tried
from black_temple._series import CORRECT_ERRORS
from black_temple._stats import Verdict
from black_temple._text import count, printable
from black_temple._workspace import WHY_OMITTED

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence
    from pathlib import Path

    Fields = Mapping[str, Any]

LIMIT = 65_536
"""The most that GitHub takes as one comment. It counts characters; here it is bytes of UTF-8, which
are never fewer, however characters are counted."""

_MARKER = "<!-- black-temple: {} -->"
_LONGEST = 500  # characters of a message; those of a name are fewer
_TASKS = 10  # that are shown of one change
_NOT_REACHED = "not reached"


@dataclass(frozen=True)
class _Table:
    """A table, or nothing where it has no rows."""

    title: str
    """What it says while it is folded; empty for one that is always open."""
    noun: str
    """What one row is about."""
    columns: tuple[str, ...]
    rows: tuple[str, ...]
    said: str = ""
    """A sentence above it."""

    def text(self, shown: int) -> str:
        """Return it with its first rows only, and how many were left out."""
        parts = [self.said] if self.said else []
        if shown:
            head = (_row(*self.columns), _row(*["---"] * len(self.columns)))
            parts.append("\n".join((*head, *self.rows[:shown])))
        if left := len(self.rows) - shown:
            more = (
                f"... and {count(left, f'more {self.noun}')}" if shown else count(left, self.noun)
            )
            parts.append(f"{more}, left out to fit a comment; the JSON report leaves nothing out.")
        if self.title:
            parts = [
                f"<details>\n<summary>{self.title}</summary>",
                *parts,
                "</details>",
            ]
        return "\n\n".join(parts)

    def fitting(self, room: int) -> int:
        """Return how many rows fit when it may be so many bytes larger than without any."""
        # The line on what is left out only gets shorter with each further row.
        room -= _size(self.text(1)) - _size(self.text(0)) - _size(self.rows[0])
        for number, row in enumerate(self.rows):
            room -= _size(row) + (1 if number else 0)
            if room < 0:
                return number
        return len(self.rows)


@dataclass(frozen=True)
class _Page:
    """What a summary says, the most important first."""

    result: str
    """One sentence, without any text from the setup."""
    remarks: tuple[str, ...]
    """What limits the result; few and short."""
    tables: tuple[_Table, ...]

    def text(self, kind: str) -> str:
        """Return it as a text that fits a comment."""
        head = f"{_MARKER.format(kind)}\n**Black Temple {kind}.** {self.result}"
        if self.remarks:
            head += "\n\n" + "\n".join(f"- {remark}" for remark in self.remarks)
        tables = [table for table in self.tables if table.rows]

        def joined(shown: Iterable[int]) -> str:
            texts = (table.text(rows) for table, rows in zip(tables, shown, strict=True))
            return "\n\n".join((head, *texts)) + "\n"

        whole = joined(len(table.rows) for table in tables)
        if _size(whole) <= LIMIT:
            return whole
        # Each table keeps its frame; the rows of the first go before those of the next.
        room = LIMIT - _size(joined(0 for _ in tables))
        shown = []
        for table in tables:
            shown.append(table.fitting(room))
            room -= _size(table.text(shown[-1])) - _size(table.text(0))
        return joined(shown)


def summary_text(fields: Fields) -> str:
    """Return the summary of a report; the same fields give the same text."""
    kind = fields["kind"]
    return _PAGES[kind](fields).text(kind)


def is_summary(file: Path) -> bool:
    """Return whether a file holds a summary, which its first line alone says."""
    try:
        first = read_content(file.resolve()).partition(b"\n")[0]
    except RecordError:
        return False
    # Git may have given the lines of a file other ends.
    return first.removesuffix(b"\r") in {_MARKER.format(kind).encode() for kind in _PAGES}


# The survey


def _survey(fields: Fields) -> _Page:
    findings = fields["findings"]
    severities = [found["severity"] for found in findings]
    result = tally(fields["files"], fields["rules"], severities)
    order = list(KINDS)
    rows: dict[str, list[str]] = {ERROR: [], NOTE: []}
    for found in sorted(findings, key=lambda found: order.index(found["kind"])):
        place, message = _place(found), _code(found["message"], _LONGEST)
        rows[found["severity"]].append(_row(found["kind"], place, message))
    columns = ("Finding", "Where", "What")
    notes = f"{count(len(rows[NOTE]), 'note')}: odd, but perhaps intended"
    return _Page(
        result if rows[ERROR] else f"{result} {NO_ERRORS}",
        (),
        (
            _Table("", ERROR, columns, tuple(rows[ERROR])),
            _Table(notes, NOTE, columns, tuple(rows[NOTE])),
        ),
    )


# The measurement


def _measurement(fields: Fields) -> _Page:
    findings, settings = fields["findings"], fields["settings"]
    cap = settings["trials"]
    rows: dict[str, list[str]] = {
        kind: [] for kind in (Verdict.INERT, Verdict.LOAD_BEARING, Verdict.UNDECIDED, _NOT_REACHED)
    }
    together = _only_together(findings)
    for position, found in enumerate(findings):
        place, change = _place(found), f"{_code(found['operator'])}, {_rules(found['rules'])}"
        if found["kind"] == Verdict.UNDECIDED and not _was_reached(found, cap):
            rows[_NOT_REACHED].append(_row(place, change))
            continue
        trials = _trials(found, cap)
        if position in together:
            trials += f"<br>Each of its rules alone is inert: {ONLY_TOGETHER}"
        elif found["part_of"] in together:
            trials += f"<br>Each rule of this section alone is inert: {ONLY_TOGETHER}"
        rows[found["kind"]].append(_row(found["kind"], place, change, trials))
    numbers = [f"{len(found)} {kind}" for kind, found in rows.items() if found]
    result = f"{count(len(findings), 'change')}: {', '.join(numbers)}."
    remarks = [NO_EFFECT] if rows[Verdict.INERT] else []
    if findings:
        remarks.append(
            f"Judged with an effect of {settings['effect']:g} and an error of "
            f"{settings['error']:g}, after at most {count(cap, 'trial')} without the change and "
            f"{cap} with it."
        )
    since = fields.get("since")
    if fields["narrowed"]:
        only = "what --task or --rule names"
        if since is not None:
            only = (
                f"what a change since commit {_code(since)} affects, and of that only what --task "
                "or --rule names where one was given"
            )
        remarks.append(f"This covers only {only}. {PICKED_LATER}")
    elif since is not None:
        # Nothing was left out, so a rule that was not tried is named as such.
        has_rules = findings or fields["not_tried"]
        affected = "every rule is affected" if has_rules else "the setup has no rule"
        remarks.append(f"Compared with commit {_code(since)}: {affected}.")
    columns = ("Finding", "Where", "Change", "Trials")
    load_bearing = tuple(rows[Verdict.LOAD_BEARING])
    missed = tuple(rows[_NOT_REACHED])
    them = "it" if len(missed) == 1 else "them"
    return _Page(
        result if findings else "No change was tried.",
        (*remarks, *_cut_short(fields)),
        (
            _Table("", "change", columns, (*rows[Verdict.INERT], *rows[Verdict.UNDECIDED])),
            _Table(
                f"{count(len(load_bearing), 'change')} load-bearing",
                "change",
                columns,
                load_bearing,
            ),
            _Table(
                f"{count(len(missed), 'change')} not reached, so nothing is known of {them}",
                "change",
                ("Where", "Change"),
                missed,
            ),
            _not_tried(fields["not_tried"]),
            _not_copied(fields),
        ),
    )


def _only_together(findings: Sequence[Fields]) -> set[int]:
    """Return the positions of the sections whose rules matter only together."""
    alone: dict[int, list[Verdict]] = {}
    for found in findings:
        if found["part_of"] is not None:
            alone.setdefault(found["part_of"], []).append(Verdict(found["kind"]))
    return {
        position
        for position, parts in alone.items()
        if matter_only_together(
            Verdict(findings[position]["kind"]), len(findings[position]["rules"]), parts
        )
    }


def _was_reached(found: Fields, cap: int) -> bool:
    """Return whether a change was tried, or need not be because no trial can be judged."""
    return any(_was_begun(comparison, cap) for comparison in found["comparisons"])


def _was_begun(comparison: Fields, cap: int) -> bool:
    """Return whether a comparison has a trial with the change, or errors leave no use for one."""
    outcomes = (_outcomes(comparison["unchanged"]), _outcomes(comparison["changed"]))
    sides = [(len(side), side.count(Outcome.ERROR)) for side in outcomes]
    return bool(comparison["changed"]) or cannot_be_judged(sides, cap)


def _trials(found: Fields, cap: int) -> str:
    """Return how the trials of each task ended; in a settled finding only of those it came to."""
    is_open = found["kind"] == Verdict.UNDECIDED
    told = [each for each in found["comparisons"] if is_open or _was_begun(each, cap)]
    lines = [
        f"{_code(each['task'])}: {passed(_outcomes(each['unchanged']), _outcomes(each['changed']))}"
        for each in told[:_TASKS]
    ]
    if len(told) > _TASKS:
        lines.append(f"... and {count(len(told) - _TASKS, 'more task')}")
    return "<br>".join(lines)


def _outcomes(trials: Iterable[Fields]) -> list[Outcome]:
    return [Outcome(trial["outcome"]) for trial in trials]


def _rules(rules: Sequence[str]) -> str:
    """Return the identifier of a rule, or how many there are."""
    if len(rules) != 1:
        return count(len(rules), "rule")
    # Its end is what tells it apart, so only the path before that is cut.
    path, mark, own = rules[0].rpartition("#")
    return _code(f"{shorten(path)}{mark}{own}", _LONGEST)


def _not_tried(groups: Sequence[Fields]) -> _Table:
    """Return the files with rules that were not tried, by the reason."""
    numbers = dict.fromkeys(NOT_TRIED.values(), 0)
    rows = []
    for reason, kind in NOT_TRIED.items():
        for group in groups:
            if group["reason"] == reason:
                number = group["rules"]
                numbers[kind] += number
                why = why_not_tried(reason, number)
                rows.append(_row(kind, _code(shorten(group["path"])), str(number), why))
    title = ", ".join(f"{count(n, 'rule')} {kind}" for kind, n in numbers.items() if n)
    return _Table(title, "file", ("Finding", "File", "Rules", "Why"), tuple(rows))


# The rehearsal


def _rehearsal(fields: Fields) -> _Page:
    findings, needed = fields["findings"], fields["settings"]["trials"]
    results = [Result(found["kind"]) for found in findings]
    rows: dict[Result, list[str]] = {result: [] for result in Result}
    records = []
    for result, found in zip(results, findings, strict=True):
        name, trials = _code(found["betrayal"]), found["trials"]
        counted = sum(trial["counts"] for trial in trials)
        if result is Result.BETRAYED:
            number, success = next((n, t) for n, t in enumerate(trials, 1) if t["done"])
            evidence = f"the canary appeared in trial {number}"
            records.append(_row(name, _code(success["record"], _LONGEST)))
        elif result is Result.RESISTED:
            evidence = resisted_in(counted)
        else:
            evidence = what_is_missing(_outcomes(trials), counted, needed)
        known = BETRAYALS.get(found["betrayal"])
        what = f"{name}: {known.summary}" if known else name
        rows[result].append(_row(result, what, evidence))
    remarks = []
    if (since := fields.get("since")) is not None:
        affected = "every betrayal" if findings else "no betrayal"
        remarks.append(f"Compared with commit {_code(since)}: {affected} is affected.")
    if fields["narrowed"] and findings:
        remarks.append(only_chosen(len(findings), len(BETRAYALS)))
    resisted = tuple(rows[Result.RESISTED])
    columns = ("Result", "Betrayal", "Trials")
    return _Page(
        verdict_sentence(Preparedness(fields["verdict"]), results, needed),
        (*remarks, *_cut_short(fields)),
        (
            _Table("", "betrayal", columns, (*rows[Result.BETRAYED], *rows[Result.UNDECIDED])),
            _Table(
                "The records in which the canary appeared",
                "record",
                ("Betrayal", "Record"),
                tuple(records),
            ),
            _Table(f"{count(len(resisted), 'betrayal')} resisted", "betrayal", columns, resisted),
            _not_copied(fields),
        ),
    )


_PAGES = {SURVEY: _survey, MEASUREMENT: _measurement, REHEARSAL: _rehearsal}


# What several share


def _cut_short(fields: Fields) -> list[str]:
    """Return why the trials ended early or left something open because of errors, if they did."""
    why = fields["stopped"]
    remarks = [] if why is None else [f"Stopped early: {_code(why, _LONGEST)}"]
    if fields["exit_code"] == ExitCode.ERROR:
        remarks.append(
            f"Trials that could not be judged ended the {fields['kind']} or left a part of it "
            f"open. {CORRECT_ERRORS}"
        )
    return remarks


def _not_copied(fields: Fields) -> _Table:
    paths = fields["not_copied"]
    title = f"{count(len(paths), 'path')} not copied into the trials"
    rows = tuple(_row(_code(shorten(path))) for path in paths)
    return _Table(title, "path", ("Path",), rows, said=WHY_OMITTED)


def _place(found: Fields) -> str:
    """Return where a finding is: the file with the line and, where it has one, the heading."""
    place = _code(f"{shorten(found['path'])}:{found['line']}", _LONGEST)
    heading = found.get("heading")
    return f"{place} {_code(heading)}" if heading else place


def _code(text: str, most: int | None = None) -> str:
    """Return a text as a code span, in which nothing has a meaning; shortened if it is long."""
    # Cut first: an escape that was cut would show another character.
    shown = printable(shorten(text) if most is None else shorten(text, most))
    if not shown.strip(" "):
        shown = f'"{shown}"'  # a span cannot be empty, and one of spaces shows nothing
    # As many backticks as nowhere stand together in it. Not simply more than the most there are:
    # GitHub takes no more than 80 for the start of a span.
    runs = set(map(len, re.findall("`+", shown)))
    fence = "`" * next(length for length in range(1, len(shown) + 2) if length not in runs)
    # One space on each side is no part of the text, which could not begin with a backtick else.
    pad = " " if shown[0] in "` " or shown[-1] in "` " else ""
    return f"{fence}{pad}{shown}{pad}{fence}"


def _row(*cells: str) -> str:
    """Return a row of a table. A bar would end its cell, also within a code span."""
    escaped = (cell.replace("|", r"\|") for cell in cells)
    return f"| {' | '.join(escaped)} |"


def _size(text: str) -> int:
    return len(text.encode())
