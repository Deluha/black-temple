"""The user guide says what the code does: its tables, and the output of its sample run."""

import re
from pathlib import Path

import pytest

from black_temple.__main__ import main
from black_temple._exit_codes import ExitCode
from black_temple._findings import KINDS

GUIDE = (Path(__file__).parents[1] / "docs" / "user-guide.md").read_text(encoding="utf-8")


def test_the_guide_lists_every_kind_with_its_severity() -> None:
    assert re.findall(r"^\| `([a-z-]+)` \| (\w+) \|", GUIDE, re.MULTILINE) == list(KINDS.items())


def test_the_guide_lists_the_exit_codes_of_each_command() -> None:
    documented = [int(code) for code in re.findall(r"^\| (\d+) \|", GUIDE, re.MULTILINE)]
    survey = [ExitCode.NOTHING, ExitCode.FINDINGS, ExitCode.ERROR]
    assert documented == [*survey, *ExitCode]


def test_the_experiment_file_of_the_guide_runs(
    root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sample = re.search(r"```toml\n(version = 1\n.*?)```", GUIDE, re.DOTALL)
    assert sample is not None
    (root / "CLAUDE.md").write_text("Be brief.\n", encoding="utf-8")
    (root / "black-temple.toml").write_text(sample[1], encoding="utf-8")
    monkeypatch.chdir(root)
    assert main(["run"]) == ExitCode.NOTHING
    said = capsys.readouterr().out
    shown = said[: said.index("Records: ")]
    assert re.sub(r"\d\.\d s", "0.0 s", shown) in GUIDE
