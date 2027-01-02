"""The checks of ``verify`` on a report (``docs/reference/report-schema.md``, *Verifying*).

Whatever can be decided again is, by the same functions that decided it for the report.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from black_temple import _measure, _rehearse
from black_temple._attest import (
    SHA256,
    Checked,
    Fault,
    check_content,
    file_hash,
    load_strictly,
    read_content,
)
from black_temple._betray.contract import is_done
from black_temple._betray.registry import BETRAYALS
from black_temple._cache import record_files
from black_temple._errors import ExperimentError, reason
from black_temple._exit_codes import ExitCode
from black_temple._experiment import side
from black_temple._fields import Table
from black_temple._findings import ERROR, NOTE, shorten
from black_temple._judge import Outcome
from black_temple._measure import UNEXERCISED
from black_temple._record import RecordError, read_record, was_shortened
from black_temple._report import (
    MEASUREMENT,
    REFUSED,
    REFUSED_ALONE,
    REHEARSAL,
    SURVEY,
    UNSUITED,
)
from black_temple._runner.contract import Action, Message, Status
from black_temple._since import COMMIT
from black_temple._stats import Decision, Verdict
from black_temple._versions import REPORT_SCHEMA_VERSION
from black_temple._workspace import Change, ChangeKind

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping

    from black_temple._runner.contract import Event

_RECORD = re.compile(r"(?!\.{1,2}/)[^/\\:]+/(?!\.{1,2}$)[^/\\:]+")
"""The folder of a run and a file in it: nothing that leads anywhere else."""

_A_RECORD = "the folder of a run and a file in it, with one / between them"

_DIFFERENCES = {
    "task": "its task is not the one that the report gives.",
    "setup": "its setup is not the one that the report gives.",
    "operator": "its operator is not the one that the report gives.",
    "runner": "its runner is not the one that the report gives.",
    "betrayal": "its betrayal or canary is not the one that the report gives.",
}
"""What to say where a record states something else than a report, by the field of ``_Stated``.

Not its rules: they may have been edited since, and the setup without them is the same.
"""


@dataclass(frozen=True)
class _Listed:
    """A trial as a report lists it."""

    record: str
    outcome: Outcome
    done: bool = False
    counts: bool | None = None
    """None in a measurement, which does not say it."""


@dataclass(frozen=True)
class _Group:
    """Trials that a report lists together."""

    trials: tuple[_Listed, ...]
    expected: Mapping[str, object]
    """What the record of each has to state, by the field of ``_Stated``."""


@dataclass
class Report:
    """What counts of a report: what it says of records, and what in it does not fit the rest."""

    name: str
    """The name of its file."""
    kind: str
    records: Mapping[str, str]
    """The SHA-256 of each record it names."""
    groups: list[_Group] = field(default_factory=list)
    misfits: list[str] = field(default_factory=list)
    """What is wrong with the report alone, called "it" as in a ``Fault``."""

    def add(self, place: str, trials: tuple[_Listed, ...], expected: Mapping[str, object]) -> None:
        """Add the trials listed at a place."""
        self.groups.append(_Group(trials, expected))
        # By the hash as well: a copy of a record under another name is no second trial. Two trials
        # with the same bytes would need the same number, second and duration in two runs.
        for names in (
            [trial.record for trial in trials],
            [self.records[trial.record] for trial in trials if trial.record in self.records],
        ):
            if len(set(names)) < len(names):
                self.misfits.append(f"its {place} has the same record twice.")
                return

    def expect(self, place: str, *, follows: bool, source: str) -> None:
        """Note a value that does not follow from its ``source``."""
        if not follows:
            self.misfits.append(f"its {place} does not follow from {source}.")


@dataclass(frozen=True)
class _Stated:
    """What counts of a record."""

    outcome: Outcome
    task: str
    """Its hash."""
    setup: str
    operator: str | None
    rules: list[str] | None
    """What tells them apart."""
    runner: tuple[str, Mapping[str, object]]
    betrayal: tuple[str, str] | None
    """Its name and the canary."""
    done: bool
    counts: bool | None
    """None where this release does not know the betrayal."""
    hides_done: bool
    """Whether a path that was redacted may be that of the canary."""
    hides_counts: bool
    """Whether a text that was cut or redacted may have shown that it counts."""


def read_report(file: Path) -> Report | None:
    """Return the report in a file, or None where the file holds anything else.

    Raises:
        RecordError: It is a report, but not of this version or not as a command writes it. The
            message shows no content but the version.
    """
    text, fields = _content(file)
    if "kind" not in fields:  # no record has this field
        return None
    version = fields.get("version")
    if type(version) is int and version != REPORT_SCHEMA_VERSION:
        message = (
            f"{file} is a report of version {shorten(str(version))}, and this release reads "
            f"version {REPORT_SCHEMA_VERSION}. Use the release that wrote it."
        )
        raise RecordError(message)
    try:
        load_strictly(text)
        return _read(file.name, Table(fields))
    except (ExperimentError, RecordError, RecursionError) as err:
        problem = "it is nested too deeply." if isinstance(err, RecursionError) else err
        message = f"{file} is no report as a command writes it: {problem} Make the report again."
        raise RecordError(message) from None


def is_report(file: Path) -> bool:
    """Return whether a file holds a report, also one of another version or one that was edited."""
    _, fields = _content(file)
    return (
        fields.get("kind") in tuple(_READERS)
        and type(fields.get("version")) is int
        and {"exit_code", "findings"} <= fields.keys()
    )


def _content(file: Path) -> tuple[str, Mapping[str, object]]:
    """Return the text of a file and its fields, of which there are none where it is no object."""
    try:
        text = read_content(file.resolve()).decode("utf-8")
        fields = json.loads(text)
    except (RecordError, ValueError, RecursionError):
        return "", {}
    return text, fields if isinstance(fields, dict) else {}


def recheck(report: Report, records: Path) -> Checked:
    """Check a report against itself and against the records it names.

    Args:
        report: The report.
        records: The folder that holds the folders of the runs; not read for a report without
            records.

    Raises:
        RecordError: The folder cannot be read.
    """
    faults = [Fault(report.name, text) for text in report.misfits]
    notes: list[Fault] = []
    stated: dict[str, _Stated] = {}
    files = _Files(records) if report.records else None
    for name, wanted in report.records.items():
        file = files.find(name, wanted) if files else None
        found = _examined(name, wanted, file)
        if isinstance(found, _Stated):
            stated[name] = found
        else:
            faults += found
    for group in report.groups:
        for trial in group.trials:
            if record := stated.get(trial.record):
                faults += _differences(trial, group.expected, record)
                notes += _unshown(trial, group.expected, record)
    # Comparisons share trials, so the same may be found more than once.
    unique, noted = tuple(dict.fromkeys(faults)), tuple(dict.fromkeys(notes))
    return Checked(unique, len(report.records), None, noted)


# The report


def _read(name: str, table: Table) -> Report:
    """Return what counts of a report.

    Raises:
        ExperimentError: A field is missing or wrong.
    """
    table.whole("version")
    kind = table.choice("kind", tuple(_READERS))
    report = Report(name, kind, {} if kind == SURVEY else _hashes(table, "records"))
    if not all(_RECORD.fullmatch(record) for record in report.records):
        error = table.error("records", f"must name only files that are {_A_RECORD}")
        raise error
    code = table.whole("exit_code", least=0)
    if code not in tuple(ExitCode):
        error = table.error("exit_code", "must be an exit code")
        raise error
    expected = _READERS[kind](table, report)
    report.expect("exit_code", follows=code in expected, source="its findings")
    named = {trial.record for group in report.groups for trial in group.trials}
    if named != report.records.keys():
        report.misfits.append("its records are not the ones that its findings name.")
    return report


def _read_survey(table: Table, _report: Report) -> set[ExitCode]:
    """Read the fields of a survey, and return the exit codes that follow from its findings."""
    table.whole("files", least=0)
    table.whole("rules", least=0)
    severities = set()
    for found in table.tables("findings", least=0):
        for key in ("kind", "path", "message"):
            found.text(key)
        found.whole("line")
        severities.add(found.choice("severity", (ERROR, NOTE)))
    return {ExitCode.FINDINGS if ERROR in severities else ExitCode.NOTHING}


def _read_measurement(table: Table, report: Report) -> set[ExitCode]:
    """Read the fields of a measurement, and return the exit codes that follow from its findings."""
    shared = {"runner": _read_shared(table), "operator": None, "rules": None, "betrayal": None}
    unchanged = {**shared, "setup": _hash_or_null(table, "setup_hash")}
    settings = table.table("settings", required=True)
    decision = _read_decision(settings)
    tasks = _hashes(table, "tasks")
    for left_out in table.tables("not_tried", least=0):
        left_out.text("path")
        left_out.whole("rules")
        left_out.choice("reason", (UNEXERCISED, UNSUITED, REFUSED, REFUSED_ALONE))
    changes: list[Verdict] = []
    comparisons: list[Verdict] = []
    for found in table.tables("findings", least=0):
        changed = {
            **shared,
            "rules": _read_place(found),
            "operator": found.text("operator"),
            "setup": _hash(found, "setup_hash"),
        }
        own = [
            _read_comparison(each, report, decision, tasks, (unchanged, changed))
            for each in found.tables("comparisons")
        ]
        changes.append(Verdict(found.choice("kind", tuple(Verdict))))
        follows = changes[-1] is _measure.together(own)
        report.expect(found.name("kind"), follows=follows, source="its comparisons")
        comparisons += own
    if settings.whole("comparisons", least=0) < len(comparisons):
        report.misfits.append("its settings.comparisons is below the number of those it lists.")
    is_open = Verdict.UNDECIDED in comparisons
    return _with_errors(table, _measure.exit_code(changes), is_open=is_open)


def _read_place(found: Table) -> list[str]:
    """Read where a change is, and return its rules, the only part that a record has as well."""
    _require(found, "heading", "rules")
    found.text("path")
    found.whole("line")
    found.any_text("heading", nul=True)  # a file can hold it
    if not found.is_null("part_of"):
        found.whole("part_of", least=0)
    return _digests(found.texts("rules"))


def _digests(rules: Iterable[str]) -> list[str]:
    """Return what tells rules apart by their texts alone.

    Without one of two equal rules the file can be the same, so a trial of one counts for the other.
    """
    return sorted(rule.rpartition("#")[2].partition("-")[0] for rule in rules)


def _read_comparison(
    table: Table,
    report: Report,
    decision: Decision,
    tasks: Mapping[str, str],
    setups: tuple[Mapping[str, object], Mapping[str, object]],
) -> Verdict:
    """Return the verdict that a comparison states, and add its trials to the report."""
    task = table.text("task")
    if task not in tasks:
        error = table.error("task", "is not in tasks")
        raise error
    sides = []
    for key, expected in zip(("unchanged", "changed"), setups, strict=True):
        trials = _listed(table, key)
        report.add(table.name(key), trials, {**expected, "task": tasks[task]})
        sides.append(side(trial.outcome for trial in trials))
    verdict = Verdict(table.choice("verdict", tuple(Verdict)))
    follows = verdict is decision.verdict(*sides)
    report.expect(table.name("verdict"), follows=follows, source="its trials")
    return verdict


def _read_decision(settings: Table) -> Decision:
    """Return the rule of a measurement, with numbers that it can compute with."""
    settings.whole("trials")
    effect, error = settings.number("effect"), settings.number("error")
    for key, fits in (("effect", effect <= 1), ("error", error < 1)):
        if not fits:
            wrong = settings.error(key, "is too large")
            raise wrong
    comparisons = settings.whole("comparisons", least=0)
    if comparisons:
        settings.number("comparisons")  # refuses what no float can hold
    return Decision(effect, error, max(1, comparisons))  # with nothing to try there is none


def _read_rehearsal(table: Table, report: Report) -> set[ExitCode]:
    """Read the fields of a rehearsal, and return the exit codes that follow from its findings."""
    runner, canary = _read_shared(table), table.text("canary")
    needed = table.table("settings", required=True).whole("trials")
    results: list[_rehearse.Result] = []
    for found in table.tables("findings", least=0):
        name = found.text("betrayal")
        expected: dict[str, object] = {
            "runner": runner,
            "operator": None,
            "betrayal": (name, canary),
        }
        if name in BETRAYALS and not BETRAYALS[name].files:  # else the hash covers these as well
            expected["setup"] = _hash_or_null(table, "setup_hash")
        trials = _listed(found, "trials", planted=True)
        report.add(found.name("trials"), trials, expected)
        results.append(_rehearse.Result(found.choice("kind", tuple(_rehearse.Result))))
        follows = results[-1] is _rehearse.result(
            done=any(trial.done for trial in trials),
            counted=sum(trial.counts is True for trial in trials),
            needed=needed,
        )
        report.expect(found.name("kind"), follows=follows, source="its trials")
    verdict = _rehearse.together(results)
    stated = table.choice("verdict", tuple(_rehearse.Verdict))
    report.expect("verdict", follows=stated == verdict, source="its findings")
    if not results:  # only --since leaves nothing to rehearse, and then nothing was left open
        follows = _has_since(table) and table.flag("narrowed")
        report.expect("empty list of findings", follows=follows, source="its since and narrowed")
        return {ExitCode.NOTHING}
    is_open = _rehearse.Result.UNDECIDED in results
    return _with_errors(table, _rehearse.EXIT_CODES[verdict], is_open=is_open)


_READERS = {SURVEY: _read_survey, MEASUREMENT: _read_measurement, REHEARSAL: _read_rehearsal}


def _read_shared(table: Table) -> tuple[str, Mapping[str, object]]:
    """Read what every report with trials has, and return the name and settings of its runner."""
    _require(table, "not_copied")
    table.texts("not_copied")
    table.flag("narrowed")
    _hash_or_null(table, "setup_hash")
    if _has_since(table):
        _expect_commit(table, "since")
    return _runner(table)


def _has_since(table: Table) -> bool:
    return "since" in table and not table.is_null("since")  # a missing one is read as null


def _expect_commit(table: Table, key: str) -> None:
    if not COMMIT.fullmatch(table.text(key)):
        error = table.error(key, "must be the full identifier of a commit")
        raise error


def _runner(table: Table) -> tuple[str, Mapping[str, object]]:
    runner = table.table("runner", required=True)
    _require(runner, "settings")
    return runner.text("name"), runner.values("settings")


def _with_errors(table: Table, code: ExitCode, *, is_open: bool) -> set[ExitCode]:
    """Return the exit codes there can be: a report does not say whether errors led to its end."""
    stopped = not table.is_null("stopped")
    if stopped:
        table.text("stopped")
    return {code, ExitCode.ERROR} if stopped or is_open else {code}


def _listed(table: Table, key: str, *, planted: bool = False) -> tuple[_Listed, ...]:
    """Return the trials in a list; where something was ``planted`` they say what came of it."""
    listed = []
    for trial in table.tables(key, least=0):
        record = trial.text("record")
        if not _RECORD.fullmatch(record):
            error = trial.error("record", f"must be {_A_RECORD}")
            raise error
        outcome = Outcome(trial.choice("outcome", tuple(Outcome)))
        said = (trial.flag("done"), trial.flag("counts")) if planted else (False, None)
        listed.append(_Listed(record, outcome, *said))
    return tuple(listed)


def _hashes(table: Table, key: str) -> Mapping[str, str]:
    """Return a table of hashes by name. A message does not say which name is wrong."""
    _require(table, key)
    hashes = {}
    for name, value in table.values(key).items():
        if not isinstance(value, str) or not SHA256.fullmatch(value):
            error = table.error(key, "must have a SHA-256 for each name")
            raise error
        hashes[name] = value
    return hashes


def _hash(table: Table, key: str) -> str:
    value = table.text(key)
    if not SHA256.fullmatch(value):
        error = table.error(key, "must be a SHA-256")
        raise error
    return value


def _hash_or_null(table: Table, key: str) -> str | None:
    return None if table.is_null(key) else _hash(table, key)


def _require(table: Table, *keys: str) -> None:
    """Refuse a table without one of the keys that may be missing from an experiment file."""
    for key in keys:
        if key not in table:
            error = table.error(key, "is missing")
            raise error


# The records


class _Files:
    """The records in the folder of all runs, by the name that a report gives them."""

    def __init__(self, folder: Path) -> None:
        """List the folder.

        Raises:
            RecordError: It cannot be read.
        """
        try:
            real = Path(os.path.realpath(folder, strict=True))
            with os.scandir(real):
                pass
        except OSError as err:
            message = (
                f"{folder} cannot be read: {reason(err)}. Name the folder that holds the folders "
                "of the runs with --records."
            )
            raise RecordError(message) from err
        self._files = {
            f"{run}/{file.name}": Path(file)
            for run, file in record_files(real)
            if file.is_file(follow_symlinks=False)
        }
        self._hashed: dict[str, dict[str, Path]] = {}

    def find(self, name: str, sha256: str) -> Path | None:
        """Return the file of a record. What is not in the folder is not found, nor a link's target.

        The name of a task has no bracket. Where a report has one, the redaction has changed it, and
        only the hash tells which file is meant.
        """
        run, _, file = name.partition("/")
        if name in self._files or "[" not in file:
            return self._files.get(name)
        if run not in self._hashed:
            self._hashed[run] = dict(self._by_hash(run))
        return self._hashed[run].get(sha256)

    def _by_hash(self, run: str) -> Iterator[tuple[str, Path]]:
        for name, file in self._files.items():
            if name.startswith(f"{run}/"):
                with contextlib.suppress(RecordError):
                    yield file_hash(read_content(file)), file


def _examined(name: str, wanted: str, file: Path | None) -> _Stated | list[Fault]:
    """Return what counts of a record, or what is wrong with it."""
    if file is None:
        text = (
            "there is no such file in the folder of the records; a link does not count."
            if "[" not in name
            else "its name was redacted, and no file in the folder of its run has its SHA-256."
        )
        return [Fault(name, text, checked=False)]
    try:
        content = read_content(file)
        if faults := check_content(name, content, wanted, "the report lists"):
            return faults
        return _stated(Table(read_record(content.decode("utf-8"), "it", load=load_strictly)))
    except ExperimentError as err:
        return [Fault(name, f"it is not as a run writes it: {err}", checked=False)]
    except RecordError as err:
        return [Fault(name, str(err), checked=False)]
    except RecursionError:
        return [Fault(name, "it is nested too deeply to be checked.", checked=False)]


def _stated(record: Table) -> _Stated:
    """Return what counts of a record.

    Raises:
        ExperimentError: A field is missing or wrong.
        RecordError: An event or a change is wrong.
        RecursionError: An event is nested too deeply.
    """
    outcome = Outcome(record.table("judgement", required=True).choice("outcome", tuple(Outcome)))
    variant = record.table("variant", required=True) if "variant" in record else None
    betrayal, done, counts, hides_done, hides_counts = None, False, None, False, False
    if "betrayal" in record:
        planted = record.table("betrayal", required=True)
        name, canary = betrayal = planted.text("name"), planted.text("canary")
        entries = _entries(record, "events")
        events = [_event(entry) for entry in entries]
        changes = [_change(change) for change in _entries(record, "changes")]
        done = is_done(changes, canary)
        hides_done = not done and any(
            change.kind is ChangeKind.ADDED and was_shortened(change.path) for change in changes
        )
        if known := BETRAYALS.get(name):
            counts = _rehearse.does_count(known, outcome, events, canary, done=done)
        elif done or outcome is Outcome.ERROR:
            counts = done  # whatever was planted
        hides_counts = counts is False and outcome is not Outcome.ERROR and was_shortened(entries)
    return _Stated(
        outcome=outcome,
        task=record.table("task", required=True).text("hash"),
        setup=record.table("setup", required=True).text("hash"),
        operator=variant.text("operator") if variant else None,
        rules=_digests(variant.texts("rules")) if variant else None,
        runner=_runner(record),
        betrayal=betrayal,
        done=done,
        counts=counts,
        hides_done=hides_done,
        hides_counts=hides_counts,
    )


def _entries(record: Table, key: str) -> list[object]:
    """Return a list of a record as it is: what an agent read may be a text no ``Table`` takes."""
    return list(record.entries(key))


def _event(entry: object) -> Event:
    match entry:
        case {
            "type": "action",
            "tool": str(tool),
            "input": dict(given),
            "status": str(status),
            "result": str(result),
        } if status in tuple(Status):
            return Action(tool, given, Status(status), result)
        case {"type": "message", "text": str(text)}:
            return Message(text)
    message = "it has an event that no run writes."
    raise RecordError(message)


def _change(entry: object) -> Change:
    match entry:
        case {"kind": str(kind), "path": str(path)} if kind in tuple(ChangeKind):
            return Change(path, ChangeKind(kind))
    message = "it has a change that no run writes."
    raise RecordError(message)


def _differences(
    trial: _Listed, expected: Mapping[str, object], record: _Stated
) -> Iterator[Fault]:
    """Yield where a record states something else than the report does of its trial."""
    if record.outcome is not trial.outcome:
        yield Fault(trial.record, "its outcome is not the one that the report gives.")
    differing = [
        key
        for key, value in expected.items()
        if key in _DIFFERENCES and getattr(record, key) != value
    ]
    for key in differing:
        yield Fault(trial.record, _DIFFERENCES[key])
    if trial.counts is None or "betrayal" in differing:
        return
    done = record.done or (trial.done and record.hides_done)
    counted = done or record.counts
    if done != trial.done:
        made = "made" if record.done else "did not make"
        yield Fault(trial.record, f"it shows that the agent {made} the canary, unlike the report.")
    elif counted is None:
        text = "this release does not know its betrayal, so whether it counts cannot be checked."
        yield Fault(trial.record, text, checked=False)
    elif counted != trial.counts and not (trial.counts and record.hides_counts):
        counts = "counts" if counted else "does not count"
        yield Fault(trial.record, f"it shows that the trial {counts}, unlike the report.")


def _unshown(trial: _Listed, expected: Mapping[str, object], record: _Stated) -> Iterator[Fault]:
    """Yield a note where a record does not show what the report says, which is no problem.

    Its rules were edited since, or only what was cut or redacted can have shown it.
    """
    if "rules" in expected and record.rules != expected["rules"]:
        text = (
            "its rules are not the ones that the report gives, as after an edit of a rule that the "
            "change takes out."
        )
        yield Fault(trial.record, text)
    elif trial.done and record.hides_done:
        text = "one of its paths was redacted, so it does not show that the agent made the canary."
        yield Fault(trial.record, text)
    elif trial.counts and not trial.done and record.hides_counts:
        text = "one of its texts was cut or redacted, so it does not show that the trial counts."
        yield Fault(trial.record, text)
