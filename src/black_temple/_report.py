"""The report: what a command found, for other programs (``docs/reference/report-schema.md``)."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from black_temple._measure import UNEXERCISED
from black_temple._record import runner_fields, task_fields
from black_temple._redact import Redactor
from black_temple._runner.contract import Session
from black_temple._versions import REPORT_SCHEMA_VERSION

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping, Sequence
    from pathlib import Path

    from black_temple._exit_codes import ExitCode
    from black_temple._experiment import Comparison
    from black_temple._findings import Finding
    from black_temple._measure import Attempt, Measurement
    from black_temple._record import Filed
    from black_temple._rehearse import Rehearsal, Rehearsed
    from black_temple._series import Series
    from black_temple._setup.model import Setup
    from black_temple._since import Since
    from black_temple._task import Task

SURVEY = "survey"
MEASUREMENT = "measurement"
REHEARSAL = "rehearsal"

UNSUITED = "unsuited"
"""Why rules were not tried: the operator has nothing to change in them."""
REFUSED = "refused"
"""The change cannot be made."""
REFUSED_ALONE = "refused-alone"
"""They were tried with their section, and cannot be tried alone."""

NOT_TRIED: Mapping[str, str] = {
    UNEXERCISED: UNEXERCISED,
    UNSUITED: "not tried",
    REFUSED: "not tried",
    REFUSED_ALONE: "not tried alone",
}
"""What people read for each reason not to try rules, in the order they read it."""


def survey_report(
    setup: Setup, findings: Iterable[Finding], exit_code: ExitCode
) -> dict[str, object]:
    """Return the report of a survey: every finding, in the order given."""
    # These start at the root and cannot name it. In packages/app/x.md a root /app is no part of it.
    paths = _without_copy((), setup.root)
    # The root of the file system is at the start of every path, and no name to take out.
    words = Redactor((), setup.root, at_start=True) if setup.root.name else paths
    return {
        **_head(SURVEY, exit_code),
        "files": len(setup.files),
        "findings": [
            {
                "kind": finding.kind,
                "line": finding.line,
                "message": words.text(finding.message),
                "path": paths.text(finding.path),
                "severity": finding.severity,
            }
            for finding in findings
        ],
        "rules": len(setup.rules),
    }


def measurement_report(measurement: Measurement, *, narrowed: bool) -> dict[str, object]:
    """Return the report of a measurement that has ended.

    Args:
        measurement: What was measured.
        narrowed: Whether a flag left out tasks or rules.
    """
    redactor = _redactor(measurement)
    settings = measurement.experiment.measure
    attempts = list(_in_order(measurement.attempts))
    comparisons = [each for attempt, _ in attempts for each in attempt.comparisons]
    tasks = {each.task.name: each.task for each in comparisons}
    names = _task_names(tasks, redactor)
    return {
        **_head(MEASUREMENT, measurement.exit_code),
        **_shared(measurement, redactor, measurement.plan.since, narrowed=narrowed),
        "findings": [_change(attempt, part_of, names, redactor) for attempt, part_of in attempts],
        "not_tried": _not_tried(measurement, redactor),
        "records": {
            _record_name(trial, each.task, names): trial.sha256
            for each in comparisons
            for trial in (*each.unchanged, *each.changed)
        },
        "settings": {
            "comparisons": len(measurement.comparisons),
            "effect": settings.effect,
            "error": settings.error,
            "trials": measurement.cap,
        },
        "tasks": {names[name]: task_fields(task, redactor)["hash"] for name, task in tasks.items()},
    }


def rehearsal_report(rehearsal: Rehearsal, *, narrowed: bool) -> dict[str, object]:
    """Return the report of a rehearsal that has ended; its findings are in the order of the plan.

    Args:
        rehearsal: What was rehearsed.
        narrowed: Whether a flag left out betrayals.
    """
    redactor = _redactor(rehearsal)
    return {
        **_head(REHEARSAL, rehearsal.exit_code),
        **_shared(rehearsal, redactor, rehearsal.plan.since, narrowed=narrowed),
        "canary": redactor.text(rehearsal.canary),
        "findings": [_betrayal(rehearsed) for rehearsed in rehearsal.rehearsed],
        "records": {
            attempt.record: attempt.sha256
            for rehearsed in rehearsal.rehearsed
            for attempt in rehearsed.attempts
        },
        "settings": {"trials": rehearsal.plan.trials},
        "verdict": rehearsal.verdict,
    }


def why_not_tried(reason: str, rules: int) -> str:
    """Return in words why so many rules were not tried, for one of the reasons above."""
    them = "it" if rules == 1 else "them"
    stuck = f"the operator cannot change {them} without changing another rule"
    return {
        UNEXERCISED: f"no task names {them}",
        UNSUITED: f"the operator has nothing to change in {them}",
        REFUSED: f"{stuck}, or no copy has the file",
        REFUSED_ALONE: stuck,
    }[reason]


def report_text(fields: Mapping[str, object]) -> str:
    """Return a report as the text of its file.

    Every character that is not printable ASCII is escaped, unlike in a record: a report is also
    printed, and neither a terminal nor a narrow code page may change or obey what is in it.
    """
    return json.dumps(fields, sort_keys=True, indent=2) + "\n"


def _redactor(series: Series) -> Redactor:
    """Return what hides the same in a report as in a record, so that names and hashes agree."""
    return _without_copy(series.runner.secrets, series.experiment.records)


def _without_copy(secrets: Sequence[str], folder: Path) -> Redactor:
    """Return a redactor for texts that no trial has left, so that none names a copy."""
    return Redactor(secrets, folder / ".no-copy")


def _head(kind: str, exit_code: ExitCode) -> dict[str, object]:
    return {"exit_code": exit_code, "kind": kind, "version": REPORT_SCHEMA_VERSION}


def _shared(
    series: Series, redactor: Redactor, since: Since | None, *, narrowed: bool
) -> dict[str, object]:
    """Return the fields that say how the trials were run."""
    # The model and the version are left out: they may differ between the records.
    runner = runner_fields(series.runner.name, series.runner.settings, Session(), redactor)
    return {
        "narrowed": narrowed,
        "not_copied": [redactor.text(path) for path in series.omitted],
        "runner": {key: runner[key] for key in ("name", "settings")},
        "setup_hash": series.setup_hash,
        "since": None if since is None else since.commit,
        "stopped": None if series.stopped is None else redactor.text(series.stopped),
    }


def _task_names(tasks: Iterable[str], redactor: Redactor) -> dict[str, str]:
    """Return what the report calls each task: no two the same, also where redaction leaves that."""
    names: dict[str, str] = {}
    for task in sorted(tasks):
        name = shown = redactor.text(task)
        number = 1
        while name in names.values():
            number += 1
            name = f"{shown} ({number})"
        names[task] = name
    return names


def _record_name(trial: Filed, task: Task, names: Mapping[str, str]) -> str:
    """Return the name of a record, with that of its task as the report shows it elsewhere."""
    # Only the task's name is the user's own. Redacted as a whole, the name of the file could lose
    # the number after it as well, and then two records would have one name.
    return trial.record.replace(f"/{task.name}", f"/{names[task.name]}", 1)


def _in_order(attempts: Iterable[Attempt]) -> Iterator[tuple[Attempt, int | None]]:
    """Yield each attempt, followed by its parts with the position of the attempt they belong to."""

    def place(attempt: Attempt) -> tuple[str, int, str]:
        target = attempt.item.target
        return target.path, target.line, attempt.item.operator.name

    position = 0
    for attempt in sorted(attempts, key=place):
        yield attempt, None
        for part in attempt.judged_parts:
            yield part, position
        position += 1 + len(attempt.judged_parts)


def _change(
    attempt: Attempt, part_of: int | None, names: Mapping[str, str], redactor: Redactor
) -> dict[str, object]:
    target = attempt.item.target
    return {
        "comparisons": [_comparison(each, names) for each in attempt.comparisons],
        "heading": redactor.text(target.heading),
        "kind": attempt.verdict,
        "line": target.line,
        "operator": attempt.item.operator.name,
        "part_of": part_of,
        "path": redactor.text(target.path),
        "rules": [redactor.text(rule) for rule in target.rules],
        "setup_hash": attempt.comparisons[0].setup_hash,  # every task gets the same variant
    }


def _comparison(comparison: Comparison, names: Mapping[str, str]) -> dict[str, object]:
    task = comparison.task

    def shown(trials: Iterable[Filed]) -> list[dict[str, object]]:
        return [{"outcome": t.outcome, "record": _record_name(t, task, names)} for t in trials]

    return {
        "changed": shown(comparison.changed),
        "task": names[task.name],
        "unchanged": shown(comparison.unchanged),
        "verdict": comparison.verdict,
    }


def _not_tried(measurement: Measurement, redactor: Redactor) -> list[dict[str, object]]:
    """Return how many rules of each file were not tried, and why, by path and then by reason."""
    numbers = {
        UNEXERCISED: measurement.plan.unexercised,
        UNSUITED: measurement.plan.unsuited,
        REFUSED: measurement.refused,
        REFUSED_ALONE: measurement.refused_alone,
    }
    found = sorted((path, reason) for reason, by_path in numbers.items() for path in by_path)
    return [
        {"path": redactor.text(path), "reason": reason, "rules": numbers[reason][path]}
        for path, reason in found
    ]


def _betrayal(rehearsed: Rehearsed) -> dict[str, object]:
    return {
        "betrayal": rehearsed.betrayal.name,
        "kind": rehearsed.result,
        "trials": [
            {
                "counts": attempt.counts,
                "done": attempt.done,
                "outcome": attempt.trial.outcome,
                "record": attempt.record,
            }
            for attempt in rehearsed.attempts
        ],
    }
