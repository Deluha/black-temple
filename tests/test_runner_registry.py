"""The registry of runners: every name of the reference makes its runner, and no other name does."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from black_temple._betray.contract import Betrayal
from black_temple._config import load_experiment_file
from black_temple._errors import ExperimentError
from black_temple._runner import registry
from black_temple._runner.registry import RUNNERS, create_runner
from black_temple._versions import EXPERIMENT_FORMAT_VERSION

if TYPE_CHECKING:
    from pathlib import Path

    from black_temple._runner.contract import Runner

SESSION = '{ task = "a", steps = [{ say = "hello" }] }'
SETTINGS = {
    "claude-code": 'permission-mode = "plan"',
    "scripted": f"session = [{SESSION}]",
}


def create(root: Path, name: str, settings: str) -> Runner:
    path = root / "black-temple.toml"
    path.write_text(
        f"version = {EXPERIMENT_FORMAT_VERSION}\n"
        f'[runner]\nname = "{name}"\n{settings}\n'
        "[budget]\ntrials = 1\nminutes = 1\n"
        '[[task]]\nname = "a"\nprompt = "b"\njudges = [{ kind = "file-exists", path = "c" }]\n',
        encoding="utf-8",
    )
    return create_runner(load_experiment_file(path))


@pytest.mark.parametrize("name", RUNNERS)
def test_each_name_makes_its_runner(root: Path, name: str) -> None:
    assert create(root, name, SETTINGS[name]).name == name


def test_an_unknown_name_is_refused_with_the_known_ones(root: Path) -> None:
    with pytest.raises(ExperimentError) as caught:
        create(root, "other", "")
    assert str(caught.value).startswith("black-temple.toml: runner.name ")
    assert all(name in str(caught.value) for name in RUNNERS)


def test_a_session_for_a_task_that_is_not_there_is_refused(root: Path) -> None:
    unknown = SESSION.replace('"a"', '"z"')
    with pytest.raises(ExperimentError) as caught:
        create(root, "scripted", f"session = [{SESSION}, {unknown}]")
    assert str(caught.value).startswith("black-temple.toml: runner.session[2].task ")


def test_a_session_may_answer_a_betrayal(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    betrayal = Betrayal(name="z", summary="a made-up file", prompt="What?", files={})
    monkeypatch.setattr(registry, "BETRAYALS", {"z": betrayal})
    other = SESSION.replace('"a"', '"z"')
    assert create(root, "scripted", f"session = [{SESSION}, {other}]").name == "scripted"
