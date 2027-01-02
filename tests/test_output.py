"""Output: the folders of the records, and files that are whole or not there."""

from __future__ import annotations

import datetime as dt
import re
import secrets
import time
from pathlib import Path

import pytest

from black_temple._output import OutputError, RunDirectory, write_report

STARTED = dt.datetime(2026, 12, 31, 15, 5, 12, tzinfo=dt.timezone(dt.timedelta(hours=1)))


def test_a_run_gets_a_new_folder_named_after_its_start_in_utc(tmp_path: Path) -> None:
    records = tmp_path / "a" / "records"
    first = RunDirectory.create(records, STARTED)
    assert first.path.parent == records
    assert first.path.is_dir()
    assert re.fullmatch(r"20261231T140512Z-[0-9a-f]{4}", first.path.name)
    assert (records / ".gitignore").read_bytes() == b"*\n"
    assert not (tmp_path / "a" / ".gitignore").exists()


def test_a_folder_that_is_there_gets_no_gitignore(tmp_path: Path) -> None:
    RunDirectory.create(tmp_path, STARTED)
    assert not (tmp_path / ".gitignore").exists()


def test_a_folder_that_exists_is_never_taken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = iter(["aaaa", "aaaa", "bbbb"])
    monkeypatch.setattr(secrets, "token_hex", lambda _size: next(names))
    paths = [RunDirectory.create(tmp_path, STARTED).path for _ in range(2)]
    assert [path.name[-4:] for path in paths] == ["aaaa", "bbbb"]


def test_the_search_for_a_free_name_ends(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(secrets, "token_hex", lambda _size: "aaaa")
    RunDirectory.create(tmp_path, STARTED)
    with pytest.raises(OutputError, match="No free name"):
        RunDirectory.create(tmp_path, STARTED)


def test_a_file_is_written_as_utf_8_with_plain_newlines(tmp_path: Path) -> None:
    run = RunDirectory(tmp_path)
    written = run.write("note-1.json", "old")
    assert written == tmp_path / "note-1.json"
    run.write("note-1.json", "é\nb\n")
    assert (tmp_path / "note-1.json").read_bytes() == "é\nb\n".encode()
    assert [path.name for path in tmp_path.iterdir()] == ["note-1.json"]


@pytest.mark.parametrize("error", [OSError(28, "No space left on device"), KeyboardInterrupt()])
def test_a_write_that_fails_leaves_the_old_file_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    run = RunDirectory(tmp_path)
    run.write("a.json", "old")

    def fail(_self: Path, _target: Path) -> None:
        raise error

    monkeypatch.setattr(Path, "replace", fail)
    expected = OutputError if isinstance(error, OSError) else KeyboardInterrupt
    with pytest.raises(expected) as caught:
        run.write("a.json", "new")
    if expected is OutputError:
        assert "a.json cannot be written: No space left on device" in str(caught.value)
    assert [path.read_text(encoding="utf-8") for path in tmp_path.iterdir()] == ["old"]


@pytest.mark.parametrize("refusals", [1, 9, 10])
def test_a_file_that_another_program_reads_is_tried_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refusals: int
) -> None:
    run = RunDirectory(tmp_path)
    run.write("a.json", "old")
    replace, left = Path.replace, [None] * refusals
    pauses: list[float] = []

    def busy(file: Path, target: Path) -> Path:
        if left:
            left.pop()
            raise PermissionError(13, "Access is denied")
        return replace(file, target)

    monkeypatch.setattr(Path, "replace", busy)
    monkeypatch.setattr(time, "sleep", pauses.append)
    if refusals < 10:
        run.write("a.json", "new")
    else:
        with pytest.raises(OutputError, match=r"a\.json cannot be written: Access is denied"):
            run.write("a.json", "new")
    assert len(pauses) == min(refusals, 9)
    expected = "new" if refusals < 10 else "old"
    assert [path.read_text(encoding="utf-8") for path in tmp_path.iterdir()] == [expected]


def test_an_interrupt_is_not_lost_to_a_file_that_cannot_be_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_arguments: object, **_options: object) -> None:
        raise PermissionError(13, "Access is denied")

    def interrupt(_seconds: float) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(Path, "replace", refuse)
    monkeypatch.setattr(Path, "unlink", refuse)
    monkeypatch.setattr(time, "sleep", interrupt)
    with pytest.raises(KeyboardInterrupt):
        RunDirectory(tmp_path).write("a.json", "new")


def test_a_file_in_the_place_of_the_folder_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "records").write_text("", encoding="utf-8")
    with pytest.raises(OutputError, match="records"):
        RunDirectory.create(tmp_path / "records", STARTED)


def test_a_broken_link_in_the_place_of_the_folder_is_an_error_that_says_so(tmp_path: Path) -> None:
    try:
        (tmp_path / "records").symlink_to(tmp_path / "missing", target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links cannot be made here")
    with pytest.raises(OutputError, match="records cannot be made: a file or a broken link"):
        RunDirectory.create(tmp_path / "records", STARTED)


def test_a_folder_without_its_gitignore_is_not_left_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_self: Path, _target: Path) -> None:
        raise OSError(28, "No space left on device")

    records = tmp_path / "records"
    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail)
        with pytest.raises(OutputError, match="No space left on device"):
            RunDirectory.create(records, STARTED)
    assert not records.exists()
    RunDirectory.create(records, STARTED)
    assert (records / ".gitignore").is_file()


def test_a_report_is_a_normal_new_file_and_leaves_no_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "plain").write_text("", encoding="utf-8")
    monkeypatch.setattr(secrets, "token_hex", lambda _: "0")
    report = tmp_path / "a.json"
    for text in ("one\n", "two\n"):
        write_report(report, text, lambda _: True, replace=True)
        assert report.read_bytes() == text.encode()
    assert report.stat().st_mode == (tmp_path / "plain").stat().st_mode
    assert {path.name for path in tmp_path.iterdir()} == {"plain", "a.json"}
    # Should the name of the unfinished file be taken, that file is somebody's.
    (tmp_path / ".a.json.0.tmp").write_text("mine", encoding="utf-8")
    with pytest.raises(OutputError, match=r"a\.json cannot be written"):
        write_report(report, "three", lambda _: True, replace=True)
    assert report.read_bytes() == b"two\n"
    assert (tmp_path / ".a.json.0.tmp").read_text(encoding="utf-8") == "mine"
