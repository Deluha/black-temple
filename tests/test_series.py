"""A series of trials: one trial with a changed copy, and what is known of it beforehand."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import tempfile
from typing import TYPE_CHECKING

import pytest

from black_temple._config import load_experiment_file
from black_temple._judge import Outcome
from black_temple._record import Variant
from black_temple._runner.contract import Failure, Reason, Session
from black_temple._runner.registry import create_runner
from black_temple._series import Series
from black_temple._trial import Alteration
from black_temple._workspace import rewritten

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from black_temple._runner.contract import Request
    from black_temple._workspace import Workspace

EXPERIMENT = """\
version = 1
[runner]
name = "scripted"
[[runner.session]]
task = "a"
steps = [{ say = "done" }]
[budget]
trials = 2
minutes = 5
[[task]]
name = "a"
prompt = "Go."
judges = [{ kind = "file-contains", path = "CLAUDE.md", text = "Be brief." }]
"""


class Ends:
    """A runner whose every session ends in the same way and does not say what it cost."""

    name = "ends"
    calls_model = False
    secrets = ()

    def __init__(self, reason: Reason | None) -> None:
        self.settings: dict[str, str] = {}
        self._failure = Failure(reason, "It broke.") if reason else None

    def run(self, _: Request) -> Session:
        return Session(failure=self._failure)


@pytest.fixture
def series(
    root: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Series:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path_factory.mktemp("copies")))
    (root / "AGENTS.md").write_bytes(b"Be brief.\r\nBe kind.\r\n")
    (root / "black-temple.toml").write_text(EXPERIMENT, encoding="utf-8")
    experiment = load_experiment_file(root / "black-temple.toml")
    return Series(experiment, create_runner(experiment))


def test_the_hash_of_a_changed_copy_is_known_before_there_is_one(
    series: Series, link: Callable[[str, str], None]
) -> None:
    link("CLAUDE.md", "AGENTS.md")
    (task,) = series.experiment.tasks

    def shorter(text: str) -> str:
        return text.replace("Be brief.\n", "")

    def change(workspace: Workspace) -> None:
        workspace.rewrite("CLAUDE.md", shorter)

    with series.opened():
        snapshot = series.snapshot
        raw = (snapshot.root / "AGENTS.md").read_bytes()
        changed = hashlib.sha256(rewritten("AGENTS.md", raw, shorter)).hexdigest()
        files = {**snapshot.files, "AGENTS.md": changed}
        expected = dataclasses.replace(snapshot, files=files).digest
        alteration = Alteration(Variant("shorten", ()), change)
        series.try_task(task, 1, name="a-1-with.json", alteration=alteration)
        assert series.may_go_on()
        series.try_task(task, 1, name="a-1-without.json")
        assert not series.may_go_on()
        assert [trial.setup_hash for trial in series.trials] == [expected, snapshot.digest]
    assert [trial.outcome for trial in series.trials] == [Outcome.FAILED, Outcome.PASSED]
    assert "2 trials" in (series.stopped or "")
    assert series.folder is not None
    assert series.recorded == 2
    record = json.loads((series.folder / "a-1-with.json").read_text(encoding="utf-8"))
    assert record["judgement"]["outcome"] == "failed"
    assert (series.folder / "a-1-without.json").is_file()


@pytest.mark.parametrize(
    ("reason", "said", "by_errors", "by_cost"),
    [
        (Reason.HARNESS_ERROR, "ended in an error and did not say what it cost", True, False),
        (Reason.UNREADABLE, "so the limit of $5.00 cannot be kept. Correct the error", True, False),
        (Reason.NOT_STARTED, "could not be started", True, False),
        (Reason.BUDGET, "the budget ended the last trial", False, False),
        (None, "Take cost out of [budget]", False, True),
    ],
)
def test_a_cost_that_is_not_known_is_blamed_on_the_error_if_there_was_one(
    series: Series, reason: Reason | None, said: str, by_errors: bool, by_cost: bool
) -> None:
    budget = dataclasses.replace(series.experiment.budget, cost=5.0)
    series.experiment = dataclasses.replace(series.experiment, budget=budget)
    series.runner = Ends(reason)
    (task,) = series.experiment.tasks
    with series.opened():
        series.try_task(task, 1, name="a-1.json")
        goes_on = series.may_go_on()
    assert not goes_on
    assert said in (series.stopped or "")
    assert ("Take cost out" in (series.stopped or "")) is by_cost
    assert (series.stopped_by_errors, series.stopped_by_unknown_cost) == (by_errors, by_cost)


def test_without_a_limit_an_error_of_unknown_cost_stops_nothing(series: Series) -> None:
    series.runner = Ends(Reason.HARNESS_ERROR)
    (task,) = series.experiment.tasks
    with series.opened():
        series.try_task(task, 1, name="a-1.json")
        goes_on = series.may_go_on()
        series.try_task(task, 2, name="a-2.json")
        goes_on_after_all = series.may_go_on()
    assert (goes_on, goes_on_after_all) == (True, False)
    assert (series.stopped_by_errors, series.stopped_by_unknown_cost) == (False, False)
