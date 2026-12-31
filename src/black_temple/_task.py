"""A task: what the agent is asked to do, how often, and how the outcome is judged."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from black_temple._judge import read_judge

if TYPE_CHECKING:
    from black_temple._fields import Table
    from black_temple._judge import Judge

_NAME = re.compile(r"[a-z0-9-]{1,64}")
_TIMEOUT = 300.0


@dataclass(frozen=True)
class Task:
    """One task of an experiment."""

    name: str
    prompt: str
    trials: int
    timeout: float
    """Seconds after which a trial is stopped."""
    judges: tuple[Judge, ...]


def read_task(table: Table) -> Task:
    """Return the task a table describes.

    Raises:
        ExperimentError: A key is missing, wrong or not known.
    """
    name = table.text("name")
    if not _NAME.fullmatch(name):
        error = table.error("name", "must be lower-case letters, digits and hyphens, at most 64")
        raise error
    task = Task(
        name=name,
        prompt=table.text("prompt"),
        trials=table.whole("trials", 1),
        timeout=table.number("timeout", _TIMEOUT),
        judges=tuple(read_judge(item) for item in table.tables("judges")),
    )
    table.done()
    return task
