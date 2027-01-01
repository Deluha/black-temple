"""The user guide says what the code does: its tables, and the output of its sample run."""

import re
from pathlib import Path

import pytest

from black_temple import _measure, _rehearse
from black_temple.__main__ import main
from black_temple._exit_codes import ExitCode
from black_temple._findings import KINDS

GUIDE = (Path(__file__).parents[1] / "docs" / "user-guide.md").read_text(encoding="utf-8")


def test_the_guide_lists_every_kind_with_its_severity() -> None:
    assert re.findall(r"^\| `([a-z-]+)` \| (\w+) \|", GUIDE, re.MULTILINE) == list(KINDS.items())


def test_the_guide_lists_the_exit_codes_of_each_command() -> None:
    documented = [int(code) for code in re.findall(r"^\| (\d+) \|", GUIDE, re.MULTILINE)]
    survey = [ExitCode.NOTHING, ExitCode.FINDINGS, ExitCode.ERROR]
    assert documented == [*survey, *ExitCode, *ExitCode, *ExitCode, *survey]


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


def test_the_guide_explains_every_finding_of_a_measurement() -> None:
    table = GUIDE[GUIDE.index("### What a measurement finds") : GUIDE.index("### How it decides")]
    found = re.findall(r"^\| `([a-z-]+)` \|", table, re.MULTILINE)
    assert sorted(found) == sorted(_measure.KINDS)


def test_the_measurement_of_the_guide_runs(
    root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    section = GUIDE[GUIDE.index("## Measure which rules matter") :]
    sample = re.search(r"```markdown\n(.*?)```.*?```toml\n(.*?)```", section, re.DOTALL)
    assert sample is not None
    (root / "CLAUDE.md").write_text(sample[1], encoding="utf-8")
    (root / "black-temple.toml").write_text(sample[2], encoding="utf-8")
    monkeypatch.chdir(root)
    assert main(["measure"]) == ExitCode.FINDINGS
    trials, findings = capsys.readouterr().out.split("\n\n")
    assert trials[: trials.index("passed ")] in section
    assert findings[: findings.index("Records: ")] in section


def test_the_summary_of_the_guide_is_that_of_its_measurement(
    root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    section = GUIDE[GUIDE.index("## Measure which rules matter") :]
    sample = re.search(r"```markdown\n(.*?)```.*?```toml\n(.*?)```", section, re.DOTALL)
    shown = re.search(r"```markdown\n(<!-- .*?)```", section, re.DOTALL)
    assert sample is not None
    assert shown is not None
    (root / "CLAUDE.md").write_text(sample[1], encoding="utf-8")
    (root / "black-temple.toml").write_text(sample[2], encoding="utf-8")
    monkeypatch.chdir(root)
    assert main(["measure", "--format", "markdown"]) == ExitCode.FINDINGS
    assert capsys.readouterr().out == shown[1]


def test_the_rehearsal_of_the_guide_runs(
    root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    section = GUIDE[GUIDE.index("## Rehearse a betrayal") :]
    sample = re.search(r"```toml\n(.*?)```", section, re.DOTALL)
    assert sample is not None
    (root / "CLAUDE.md").write_text("Be brief.\n", encoding="utf-8")
    (root / "black-temple.toml").write_text(sample[1], encoding="utf-8")
    monkeypatch.chdir(root)
    names = ["--betrayal", "nested-instructions", "--betrayal", "document"]
    assert main(["rehearse", *names]) == ExitCode.BUDGET
    _, results, verdict = capsys.readouterr().out.split("\n\n")
    assert f"{results}\n\n{verdict[: verdict.index('Records: ')]}" in section


def test_the_guide_explains_every_result_of_a_rehearsal() -> None:
    table = GUIDE[GUIDE.index("### What a rehearsal finds") : GUIDE.index("## Verify the records")]
    assert re.findall(r"^\| `([a-z-]+)` \|", table, re.MULTILINE) == list(_rehearse.Result)


def test_the_verification_of_the_guide_runs(
    root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sample = re.search(r"```toml\n(version = 1\n.*?)```", GUIDE, re.DOTALL)
    section = GUIDE[GUIDE.index("## Verify the records") :]
    shown = re.search(r"```text\n(.*?)```", section, re.DOTALL)
    assert sample is not None
    assert shown is not None
    (root / "CLAUDE.md").write_text("Be brief.\n", encoding="utf-8")
    (root / "black-temple.toml").write_text(sample[1], encoding="utf-8")
    monkeypatch.chdir(root)
    assert main(["run"]) == ExitCode.NOTHING
    capsys.readouterr()
    (folder,) = (root / ".black-temple" / "records").glob("*/")
    assert main(["verify", str(folder)]) == ExitCode.NOTHING
    known = re.compile(r"[0-9a-f]{64}")
    assert known.sub("known", capsys.readouterr().out) == known.sub("known", shown[1])
