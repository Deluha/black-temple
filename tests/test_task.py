"""A task: its defaults, its name and the keys it needs."""

from __future__ import annotations

import pytest

from black_temple._errors import ExperimentError
from black_temple._fields import Table
from black_temple._judge import Judge
from black_temple._task import Task, read_task

MINIMAL = {"name": "note", "prompt": "Do it.", "judges": [{"kind": "file-exists", "path": "a"}]}


def test_a_task_has_defaults() -> None:
    judges = (Judge("file-exists", path="a"),)
    assert read_task(Table(MINIMAL)) == Task("note", "Do it.", 1, 300.0, judges, rules=None)


def test_every_key_is_read() -> None:
    judges = [{"kind": "command-run", "command": "b"}, {"kind": "file-absent", "path": "a"}]
    table = Table({**MINIMAL, "trials": 3, "timeout": 1.5, "judges": judges, "rules": ["a/"]})
    assert read_task(table) == Task(
        "note",
        "Do it.",
        3,
        1.5,
        (Judge("command-run", command="b"), Judge("file-absent", path="a")),
        ("a/",),
    )


@pytest.mark.parametrize("name", ["a", "7", "fix-the-bug-2", "a" * 64])
def test_a_name_is_accepted(name: str) -> None:
    assert read_task(Table({**MINIMAL, "name": name})).name == name


@pytest.mark.parametrize("name", ["", "Note", "a b", "a_b", "../a", "é", "a\n", "a" * 65, 7])
def test_a_name_is_refused(name: object) -> None:
    with pytest.raises(ExperimentError, match=r"^task\[1\]\.name must"):
        read_task(Table({**MINIMAL, "name": name}, "task[1]"))


@pytest.mark.parametrize(
    ("change", "place"),
    [
        ({"prompt": " "}, "prompt"),
        ({"trials": 0}, "trials"),
        ({"timeout": 0}, "timeout"),
        ({"judges": []}, "judges"),
        ({"judges": [{"kind": "file-exists"}]}, r"judges\[1\]\.path"),
        ({"trails": 3}, "trails"),
        ({"rules": []}, "rules"),
        ({"rules": [""]}, "rules"),
        ({"rules": "a.md"}, "rules"),
        ({"rules": ["a.md", 1]}, "rules"),
    ],
)
def test_a_wrong_key_is_named(change: dict[str, object], place: str) -> None:
    with pytest.raises(ExperimentError, match=rf"^task\[1\]\.{place} "):
        read_task(Table({**MINIMAL, **change}, "task[1]"))


@pytest.mark.parametrize("key", MINIMAL)
def test_a_required_key_is_missing(key: str) -> None:
    with pytest.raises(ExperimentError, match=rf"^{key} is missing"):
        read_task(Table({name: value for name, value in MINIMAL.items() if name != key}))
