"""The scope: which rules each task can exercise, and which rules none does."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from black_temple._errors import ExperimentError
from black_temple._findings import shorten
from black_temple._redact import Secrets
from black_temple._setup.discovery import loaded_at_start, owners
from black_temple._text import printable

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping

    from black_temple._setup.model import Setup
    from black_temple._setup.rules import Rule
    from black_temple._task import Task


@dataclass(frozen=True)
class Scope:
    """The rules of a setup, divided among the tasks that can exercise them."""

    exercised: Mapping[str, tuple[Rule, ...]]
    """The rules of each task by its name, in the order of the setup. A task that names none has
    none where the setup has nothing that every session loads."""

    def unexercised(self, rules: Iterable[Rule]) -> Counter[str]:
        """Return how many of these rules are in no task's scope, by the path of their file."""
        used = {rule for exercised in self.exercised.values() for rule in exercised}
        return Counter(rule.path for rule in rules if rule not in used)


def scope(setup: Setup, tasks: Iterable[Task]) -> Scope:
    """Return which rules of a setup the tasks can exercise.

    A task that names no rules has those that every session loads at its start.

    Raises:
        ExperimentError: A task names something that is no rule of the setup.
        SetupError: A file of the setup can no longer be read.
    """
    at_start = _of_files(setup, loaded_at_start(setup.root, setup.files))
    return Scope(
        {
            task.name: at_start if task.rules is None else _named(setup, task.name, task.rules)
            for task in tasks
        }
    )


def matching(setup: Setup, entry: str) -> tuple[Rule, ...]:
    """Return the rules that an entry names, in the order of the setup.

    Args:
        setup: Where to look.
        entry: A file, a folder that ends in ``/``, both relative to the setup, or the identifier of
            a rule. A link names the rules of the file it leads to.
    """
    name = entry.removeprefix("./")
    is_folder = entry.endswith("/")
    paths = [
        f.path for f in setup.files if f.path == name or (is_folder and f.path.startswith(name))
    ]
    return _of_files(setup, paths) or tuple(rule for rule in setup.rules if rule.id == name)


def _named(setup: Setup, task: str, entries: Iterable[str]) -> tuple[Rule, ...]:
    found: set[Rule] = set()
    for entry in entries:
        rules = matching(setup, entry)
        if not rules:
            # Hidden first: a secret that was cut or escaped would no longer be recognised.
            shown = shorten(printable(Secrets().hide(entry)))
            message = (
                f"task {task}: {shown} in rules matches no rule of the setup."
                " Name a file or a folder ending in /, relative to the setup, or a rule's"
                " identifier, which changes with its text."
            )
            raise ExperimentError(message)
        found.update(rules)
    return tuple(rule for rule in setup.rules if rule in found)


def _of_files(setup: Setup, paths: Collection[str]) -> tuple[Rule, ...]:
    """Return the rules of the files at these paths, any of which may be a link to another."""
    if not paths:
        return ()
    real = {file.path for path, file in owners(setup.root, setup.files).items() if path in paths}
    return tuple(rule for rule in setup.rules if rule.path in real)
