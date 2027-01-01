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
from black_temple._runner.registry import create_runner
from black_temple._series import Series
from black_temple._trial import Alteration
from black_temple._workspace import rewritten

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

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
