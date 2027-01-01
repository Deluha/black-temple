"""A series of trials: one trial with a changed copy, and what is known of it beforehand."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import tempfile
from typing import TYPE_CHECKING

import pytest

from black_temple._attest import MANIFEST
from black_temple._config import load_experiment_file
from black_temple._judge import Outcome
from black_temple._output import OutputError, RunDirectory
from black_temple._record import Variant
from black_temple._runner.contract import Failure, Reason, Session
from black_temple._runner.registry import create_runner
from black_temple._series import Series
from black_temple._trial import Alteration
from black_temple._versions import RECORD_FORMAT_VERSION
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
        alteration = Alteration(change, Variant("shorten", ()))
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


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_the_manifest_is_written_again_after_every_trial_in_the_order_of_the_run(
    series: Series,
) -> None:
    (task,) = series.experiment.tasks
    names = ["b-1.json", "a-1.json", "a-2.json"]  # not the order of the alphabet
    with series.opened():
        assert series.folder is not None
        manifest = series.folder / MANIFEST
        assert (series.manifest_hash, manifest.exists()) == (None, False)
        for number, name in enumerate(names, 1):
            series.try_task(task, number, name=name)
            listed = [{"hash": sha256(series.folder / n), "name": n} for n in names[:number]]
            written = json.loads(manifest.read_text(encoding="utf-8"))
            assert written == {"records": listed, "version": RECORD_FORMAT_VERSION}
            assert series.manifest_hash == sha256(manifest)


def test_what_an_agent_does_to_the_files_of_the_run_is_not_in_the_manifest(series: Series) -> None:
    (task,) = series.experiment.tasks
    with series.opened():
        series.try_task(task, 1, name="a-1.json")
        assert series.folder is not None
        record, manifest = series.folder / "a-1.json", series.folder / MANIFEST
        original = sha256(record)

        class Tampers(Ends):
            def run(self, request: Request) -> Session:
                record.write_text("{}", encoding="utf-8")
                manifest.write_text("{}", encoding="utf-8")
                return super().run(request)

        series.runner = Tampers(None)
        series.try_task(task, 2, name="a-2.json")
    listed = json.loads(manifest.read_text(encoding="utf-8"))["records"]
    assert [entry["hash"] for entry in listed] == [original, sha256(series.folder / "a-2.json")]
    assert sha256(record) != original
    assert series.manifest_hash == sha256(manifest)


def test_a_record_altered_as_soon_as_it_is_written_is_listed_as_it_was_written(
    series: Series, monkeypatch: pytest.MonkeyPatch
) -> None:
    write = RunDirectory.write
    written = []

    def alter(folder: RunDirectory, name: str, text: str) -> Path:
        path = write(folder, name, text)
        if name != MANIFEST:
            written.append(sha256(path))
            path.write_text("{}", encoding="utf-8")
        return path

    monkeypatch.setattr(RunDirectory, "write", alter)
    (task,) = series.experiment.tasks
    with series.opened():
        series.try_task(task, 1, name="a-1.json")
    assert series.folder is not None
    (listed,) = json.loads((series.folder / MANIFEST).read_text(encoding="utf-8"))["records"]
    assert listed == {"hash": written[0], "name": "a-1.json"}


def test_a_manifest_that_cannot_be_written_is_an_error_and_keeps_the_last_hash(
    series: Series, monkeypatch: pytest.MonkeyPatch
) -> None:
    write = RunDirectory.write

    def fail(folder: RunDirectory, name: str, text: str) -> Path:
        if name == MANIFEST:
            message = "The disk is full."
            raise OutputError(message)
        return write(folder, name, text)

    (task,) = series.experiment.tasks
    with series.opened():
        series.try_task(task, 1, name="a-1.json")
        monkeypatch.setattr(RunDirectory, "write", fail)
        with pytest.raises(OutputError, match="The disk is full"):
            series.try_task(task, 2, name="a-2.json")
    assert series.recorded == 2
    assert series.folder is not None
    assert series.manifest_hash == sha256(series.folder / MANIFEST)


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
