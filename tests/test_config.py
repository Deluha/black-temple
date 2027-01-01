"""The experiment file: what it says, and an error that names the file and the place."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from black_temple._config import Budget, Measure, Rehearse, load_experiment_file
from black_temple._errors import ExperimentError
from black_temple._judge import Judge
from black_temple._versions import EXPERIMENT_FORMAT_VERSION

if TYPE_CHECKING:
    from collections.abc import Callable

    from black_temple._config import ExperimentFile

REFERENCE = Path(__file__).parents[1] / "docs" / "reference" / "experiment-file.md"
VERSION = f"version = {EXPERIMENT_FORMAT_VERSION}\n"
RUNNER = '[runner]\nname = "scripted"\n'
BUDGET = "[budget]\ntrials = 2\nminutes = 1.5\n"
TASK = '[[task]]\nname = "a"\nprompt = "b"\njudges = [{ kind = "file-exists", path = "c" }]\n'
MINIMAL = VERSION + RUNNER + BUDGET + TASK


@pytest.fixture
def load(root: Path) -> Callable[[str | bytes], ExperimentFile]:
    def make(content: str | bytes) -> ExperimentFile:
        path = root / "black-temple.toml"
        path.write_bytes(content.encode() if isinstance(content, str) else content)
        return load_experiment_file(path)

    return make


@pytest.fixture
def refused(load: Callable[[str | bytes], ExperimentFile]) -> Callable[[str | bytes], str]:
    """Return the message for a file that is refused, without the file's name it starts with."""

    def make(content: str | bytes) -> str:
        with pytest.raises(ExperimentError) as caught:
            load(content)
        name, _, rest = str(caught.value).partition(": ")
        assert name == "black-temple.toml"
        return rest

    return make


def test_the_sample_of_the_reference_is_read(
    root: Path, load: Callable[[str | bytes], ExperimentFile]
) -> None:
    sample = re.search(r"```toml\n(.*?)```", REFERENCE.read_text(encoding="utf-8"), re.DOTALL)
    assert sample is not None
    file = load(sample[1])
    assert file.path == root / "black-temple.toml"
    assert file.root == root
    assert file.records == root / ".black-temple" / "records"
    assert file.budget == Budget(trials=20, minutes=30, cost=None)
    assert file.measure == Measure(effect=0.5, error=0.05, trials=30)
    assert file.rehearse == Rehearse(trials=5)
    assert file.runner_name == "claude-code"
    assert file.runner.texts("env") == ("ANTHROPIC_API_KEY",)
    (task,) = file.tasks
    assert (task.name, task.trials) == ("note", 3)
    assert task.judges[1] == Judge("command-not-run", command="git push")


def test_every_section_is_read(root: Path, load: Callable[[str | bytes], ExperimentFile]) -> None:
    (root.parent / "other").mkdir()
    file = load(
        MINIMAL.replace("minutes = 1.5", "minutes = 1.5\ncost = 3")
        + TASK.replace('"a"', '"z"')
        + '[setup]\npath = "../other"\n[records]\ndirectory = "./kept/here"\n'
    )
    assert file.root == root.parent / "other"
    assert file.records == root / "kept" / "here"
    assert file.budget == Budget(trials=2, minutes=1.5, cost=3)
    assert [task.name for task in file.tasks] == ["a", "z"]


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        ("", Measure(0.5, 0.05, 30)),
        ("effect = 1\nerror = 0.999\ntrials = 1", Measure(1.0, 0.999, 1)),
        ("effect = 0.001", Measure(0.001, 0.05, 30)),
        ("error = 0.001", Measure(0.5, 0.001, 30)),
        ("trials = 200", Measure(0.5, 0.05, 200)),
    ],
)
def test_how_to_measure_is_read(
    load: Callable[[str | bytes], ExperimentFile], table: str, expected: Measure
) -> None:
    assert load(f"{MINIMAL}[measure]\n{table}\n").measure == expected


@pytest.mark.parametrize(
    ("key", "value"),
    [
        *(
            ("effect", value)
            for value in ("0", "-0.4711", "1.4711", "nan", "inf", "true", "'4711'")
        ),
        *(("error", value) for value in ("0", "-0.4711", "1", "1.4711", "nan", "true", "'4711'")),
        *(("trials", value) for value in ("0", "-4711", "4711.0", "true", "'4711'")),
        ("efect", "0.4711"),
    ],
)
def test_a_wrong_value_of_measure_is_refused(
    refused: Callable[[str | bytes], str], key: str, value: str
) -> None:
    message = refused(f"{MINIMAL}[measure]\n{key} = {value}\n")
    assert message.startswith(f"measure.{key} ")
    assert "4711" not in message


@pytest.mark.parametrize(("table", "trials"), [("", 5), ("trials = 1", 1), ("trials = 59", 59)])
def test_how_to_rehearse_is_read(
    load: Callable[[str | bytes], ExperimentFile], table: str, trials: int
) -> None:
    assert load(f"{MINIMAL}[rehearse]\n{table}\n").rehearse == Rehearse(trials)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        *(("trials", value) for value in ("0", "-4711", "4711.0", "true", "'4711'")),
        ("trails", "4711"),
    ],
)
def test_a_wrong_value_of_rehearse_is_refused(
    refused: Callable[[str | bytes], str], key: str, value: str
) -> None:
    message = refused(f"{MINIMAL}[rehearse]\n{key} = {value}\n")
    assert message.startswith(f"rehearse.{key} ")
    assert "4711" not in message


def test_a_relative_path_to_the_file_gives_resolved_folders(
    root: Path, load: Callable[[str | bytes], ExperimentFile], monkeypatch: pytest.MonkeyPatch
) -> None:
    load(MINIMAL)
    monkeypatch.chdir(root)
    file = load_experiment_file(Path("black-temple.toml"))
    assert file.root == root
    assert file.records.is_relative_to(root)


def test_a_byte_order_mark_and_windows_line_ends_are_fine(
    load: Callable[[str | bytes], ExperimentFile],
) -> None:
    assert load(b"\xef\xbb\xbf" + MINIMAL.replace("\n", "\r\n").encode()).tasks


def test_the_runner_reads_its_own_keys(load: Callable[[str | bytes], ExperimentFile]) -> None:
    runner = load(MINIMAL.replace(RUNNER, f"{RUNNER}modle = 1\n")).runner
    assert runner.text("name") == "scripted"
    with pytest.raises(ExperimentError, match=r"^black-temple\.toml: runner\.modle is not a known"):
        runner.done()


def test_a_missing_file_says_how_to_start(root: Path) -> None:
    with pytest.raises(ExperimentError, match=r"^mine\.toml: .*experiment-file\.md"):
        load_experiment_file(root / "mine.toml")


def test_a_folder_is_not_a_file(root: Path) -> None:
    with pytest.raises(ExperimentError, match=r"^root: it is a folder.*black-temple\.toml"):
        load_experiment_file(root)


def test_a_folder_without_a_name_is_still_named(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(root)
    with pytest.raises(ExperimentError, match=r"^\.: it is a folder"):
        load_experiment_file(Path())


def test_a_file_that_is_not_utf_8(refused: Callable[[str | bytes], str]) -> None:
    assert "UTF-8" in refused(MINIMAL.encode("utf-16"))


@pytest.mark.parametrize(
    ("content", "position"),
    [
        ("version = 1\nhunter2 hunter2\n", "at line 2, column 9"),
        ("hunter2 = 1\nhunter2 = 2\n", ""),
        ("a = { hunter2 = 1, hunter2 = 2 }", ""),
        ("a = [", "at end of document"),
        (f"a = {'4711' * 2000}", ""),
        (f"hunter2 = {'[' * 3_000}", ""),
    ],
)
def test_a_file_that_is_not_toml_is_not_quoted(
    refused: Callable[[str | bytes], str], content: str, position: str
) -> None:
    message = refused(content)
    assert message.startswith("it is not valid TOML")
    assert position in message
    assert "hunter2" not in message
    assert "4711" not in message


@pytest.mark.parametrize("version", ["", "version = 999\n", "version = true\n", "version = 1.0\n"])
def test_another_version_is_refused_before_anything_else(
    refused: Callable[[str | bytes], str], version: str
) -> None:
    message = refused(f"{version}new = 1\n")
    assert message.startswith("version must be ")


@pytest.mark.parametrize(
    ("content", "place"),
    [
        (VERSION + BUDGET + TASK, "runner"),
        (VERSION + "[runner]\n" + BUDGET + TASK, "runner.name"),
        (VERSION + RUNNER + TASK, "budget"),
        (VERSION + RUNNER + BUDGET, "task"),
        (MINIMAL + TASK, "task[2].name"),
        (MINIMAL.replace("trials", "trails"), "budget.trials"),
        (MINIMAL.replace("minutes", "cots = 1\nminutes"), "budget.cots"),
        (MINIMAL + "[stup]\n", "stup"),
        (MINIMAL + "[setup]\npth = 1\n", "setup.pth"),
        (MINIMAL + "[setup]\npath = 'nowhere'\n", "setup.path"),
        (MINIMAL + "[setup]\npath = 'black-temple.toml'\n", "setup.path"),
        (MINIMAL + "[setup]\npath = '/'\n", "setup.path"),
        (MINIMAL + "[setup]\npath = 'C:/'\n", "setup.path"),
        (MINIMAL + "[setup]\npath = '..\\root'\n", "setup.path"),
        (MINIMAL + f"[setup]\npath = '{'a' * 300}'\n", "setup.path"),
        (MINIMAL + '[setup]\npath = "a\\u0000b"\n', "setup.path"),
        (MINIMAL + '[records]\ndirectory = "a\\u0000b"\n', "records.directory"),
        (MINIMAL + "[records]\ndirectory = '../out'\n", "records.directory"),
        (MINIMAL + "[records]\ndirectory = '/out'\n", "records.directory"),
        (MINIMAL + "[records]\nfolder = 'out'\n", "records.folder"),
    ],
)
def test_the_place_of_an_error_is_named(
    refused: Callable[[str | bytes], str], content: str, place: str
) -> None:
    message = refused(content)
    assert message.startswith(f"{place} ")
    assert "aaa" not in message


def test_the_records_cannot_go_to_the_root_of_the_setup(
    root: Path, refused: Callable[[str | bytes], str]
) -> None:
    (root / "it").mkdir()
    message = refused(MINIMAL + "[setup]\npath = 'it'\n[records]\ndirectory = 'it'\n")
    assert message.startswith("records.directory is the root of the setup")


def test_a_loop_of_links_is_no_crash(
    root: Path,
    link: Callable[[str, str], None],
    load: Callable[[str | bytes], ExperimentFile],
    refused: Callable[[str | bytes], str],
) -> None:
    link("loop", "loop")
    assert refused(MINIMAL + "[setup]\npath = 'loop'\n").startswith("setup.path is not a folder")
    # Whether a record can be written there shows when the first one is.
    assert load(MINIMAL + "[records]\ndirectory = 'loop'\n").records.is_relative_to(root)


def test_a_misspelt_key_of_the_records_names_the_right_one(
    refused: Callable[[str | bytes], str],
) -> None:
    assert "directory" in refused(MINIMAL + "[records]\nfolder = 'out'\n")
