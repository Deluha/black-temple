"""The manifest: its text and hashes, and the checks of a run and of one record against itself."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from black_temple import _attest, _record
from black_temple._attest import MANIFEST, Fault, Manifest, check_record, check_run
from black_temple._judge import Judge, Judged, Outcome
from black_temple._output import RunDirectory
from black_temple._record import Trial, digest, record, record_text
from black_temple._redact import Redactor
from black_temple._runner.contract import Message, Session
from black_temple._task import Task

if TYPE_CHECKING:
    from collections.abc import Callable


def test_a_manifest_has_the_layout_of_the_reference() -> None:
    manifest = Manifest()
    manifest.add("note-2.json", "é\n")
    manifest.add("note-1.json", "")
    first, second = (hashlib.sha256(content).hexdigest() for content in ("é\n".encode(), b""))
    assert manifest.text == (
        f"""\
{{
  "records": [
    {{
      "hash": "{first}",
      "name": "note-2.json"
    }},
    {{
      "hash": "{second}",
      "name": "note-1.json"
    }}
  ],
  "version": 1
}}
"""
    )


def test_its_hash_is_that_of_its_file(tmp_path: Path) -> None:
    manifest = Manifest()
    manifest.add("é-1.json", "{}\n")
    file = RunDirectory(tmp_path).write(MANIFEST, manifest.text)
    assert manifest.hash == hashlib.sha256(file.read_bytes()).hexdigest()


TASK = Task("a", "Go.", 1, 300.0, (Judge("file-exists", path="ok.txt"),))
REDACTOR = Redactor((), Path("no-copy"), environment={"COMPUTERNAME": "localhost"})
DEEP = 400  # Python can read it, and it is more than a run writes


def good() -> dict[str, Any]:
    """Return the fields of a record of a trial that passed."""
    trial = Trial(
        task=TASK,
        number=1,
        setup_hash="9b74",
        setup_files=1,
        runner="any",
        settings={},
        session=Session((Message("caf\udce9 é"), Message("b"))),
        changes=(),
        outcome=Outcome.PASSED,
        judged=(Judged(TASK.judges[0], passed=True, evidence="ok.txt is there"),),
        reason=None,
        message=None,
        started=dt.datetime(2026, 12, 31, tzinfo=dt.UTC),
        seconds=1.5,
    )
    return dict(record(trial, REDACTOR))


def put(folder: Path, records: dict[str, str]) -> Path:
    """Write records and a manifest that lists them as they are."""
    manifest = Manifest()
    for name, text in records.items():
        (folder / name).write_bytes(text.encode())
        manifest.add(name, text)
    (folder / MANIFEST).write_bytes(manifest.text.encode())
    return folder


def listing(*records: object, **others: object) -> str:
    return json.dumps({"records": [*records], "version": 1, **others})


ITEM = {"hash": "0" * 64, "name": "a-1.json"}


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="empty"),
        pytest.param("[" * 200_000, id="nested"),
        pytest.param('{"n": 1' + "0" * 9_999 + "}", id="huge number"),
        pytest.param("[1]", id="no object"),
        pytest.param(listing(), id="no record"),
        pytest.param(listing(ITEM, version=None), id="no version"),
        pytest.param(listing(ITEM, version=True), id="true as version"),
        pytest.param(listing(ITEM, version=1.0), id="fraction as version"),
        pytest.param(listing(ITEM, records=ITEM), id="records"),
        pytest.param(listing("a-1.json"), id="record"),
        pytest.param(listing({"hash": "0" * 64}), id="no name"),
        pytest.param(listing({**ITEM, "name": ["a"]}), id="name"),
        pytest.param(listing({**ITEM, "name": ""}), id="empty name"),
        pytest.param(listing({**ITEM, "name": "a" * 256}), id="long name"),
        pytest.param(listing({"name": "a-1.json"}), id="no hash"),
        pytest.param(listing({**ITEM, "hash": 0}), id="hash"),
        pytest.param(listing({**ITEM, "hash": "A" * 64}), id="upper case"),
        pytest.param(listing({**ITEM, "hash": "0" * 64 + "\n"}), id="newline"),
        pytest.param(listing(ITEM, {**ITEM, "hash": "1" * 64}), id="name twice"),
        pytest.param('{"version": 1, ' + listing(ITEM)[1:], id="key twice"),
        pytest.param(listing(ITEM, later=float("nan")), id="no number"),
    ],
)
def test_a_manifest_that_no_run_writes_is_not_relied_on(tmp_path: Path, text: str) -> None:
    (tmp_path / MANIFEST).write_text(text, encoding="utf-8")
    checked = check_run(tmp_path, None)
    (fault,) = checked.faults
    assert fault.name == MANIFEST
    assert fault.text.startswith("it is no manifest as a run writes it")
    assert not fault.checked
    assert checked.records == 0


def test_a_manifest_of_another_version_or_not_in_utf_8_is_refused(tmp_path: Path) -> None:
    for content, said in (
        (listing(ITEM, version=2).encode(), "it is a manifest of another version"),
        (b'"\xff"', "it is no manifest"),
    ):
        (tmp_path / MANIFEST).write_bytes(content)
        (fault,) = check_run(tmp_path, None).faults
        assert fault.text.startswith(said)
        assert not fault.checked


def test_fields_of_a_manifest_that_nobody_knows_are_ignored(tmp_path: Path) -> None:
    text = record_text(good())
    put(tmp_path, {"a-1.json": text})
    item = {"hash": hashlib.sha256(text.encode()).hexdigest(), "name": "a-1.json", "later": 1}
    (tmp_path / MANIFEST).write_text(listing(item, later=1), encoding="utf-8")
    assert check_run(tmp_path, None).faults == ()


def test_a_name_never_leads_out_of_the_folder(tmp_path: Path) -> None:
    folder = tmp_path / "run"
    folder.mkdir()
    outside = tmp_path / "a-1.json"
    outside.write_bytes(record_text(good()).encode())
    (folder / "sub").mkdir()
    (folder / "sub" / "a-1.json").write_bytes(outside.read_bytes())
    found = hashlib.sha256(outside.read_bytes()).hexdigest()
    names = ["../a-1.json", str(outside), "sub/a-1.json", "./a-1.json", ".", "sub", "a\0b"]
    text = listing(*({"hash": found, "name": name} for name in names))
    (folder / MANIFEST).write_text(text, encoding="utf-8")
    faults = check_run(folder, None).faults
    assert [fault.name for fault in faults] == names
    assert all("there is no such file" in fault.text and fault.checked for fault in faults)


def nested(depth: int) -> list[object]:
    value: list[object] = []
    for _ in range(depth):
        value = [value]
    return value


@pytest.mark.parametrize("value", [None, True, 7, "x", [], ["x"], [[]], {}, {"x": None}, [None]])
@pytest.mark.parametrize(
    "place",
    [
        ("events",),
        ("events", 1),
        ("events", 1, "previous"),
        ("task",),
        ("task", "hash"),
        ("runner",),
        ("runner", "hash"),
        ("judgement",),
        ("judgement", "outcome"),
        ("judgement", "judges"),
        ("judgement", "judges", 0),
        ("judgement", "judges", 0, "passed"),
        ("judgement", "reason"),
        ("hash",),
    ],
)
def test_a_wrong_type_is_a_problem_and_no_crash(
    tmp_path: Path, place: tuple[str | int, ...], value: object
) -> None:
    fields = good()
    *parents, last = place
    parent: Any = fields
    for key in parents:
        parent = parent[key]
    if parent[last] == value or (place == ("events",) and value == []):
        return  # as a run may write it
    parent[last] = value
    if place != ("hash",):
        del fields["hash"]
        fields["hash"] = digest(fields)
    faults = check_run(put(tmp_path, {"a-1.json": record_text(fields)}), None).faults
    assert faults
    assert all(fault.name == "a-1.json" for fault in faults)
    # An entry without the hash of the one before it is from before there was one.
    older = place == ("events", 1) and isinstance(value, dict)
    assert any(fault.checked for fault in faults) is not older


@pytest.mark.parametrize("key", ["events", "task", "runner", "judgement"])
def test_a_missing_part_is_a_problem(tmp_path: Path, key: str) -> None:
    fields = good()
    del fields[key], fields["hash"]
    fields["hash"] = digest(fields)
    (fault,) = check_run(put(tmp_path, {"a-1.json": record_text(fields)}), None).faults
    assert fault.checked


def test_what_is_read_but_too_deep_to_hash_is_no_crash(tmp_path: Path) -> None:
    # How deep either goes depends on the release of Python, so several depths are tried.
    for depth in (DEEP, 900, 980, 1_000, 3_000, 9_000, 50_000):
        text = json.dumps({**good(), "later": 0})
        text = text.replace('"later": 0', f'"later": {"[" * depth}{"]" * depth}')
        faults = check_run(put(tmp_path, {"a-1.json": text}), None).faults
        assert faults


def test_a_field_nobody_knows_is_covered(tmp_path: Path) -> None:
    fields = {**good(), "later": nested(3)}
    path = put(tmp_path, {"a-1.json": record_text(fields)}) / "a-1.json"
    (fault,) = check_record(path, None).faults
    assert fault.text == "it does not fit its own hash."
    del fields["hash"]
    fields["hash"] = digest(fields)
    put(tmp_path, {"a-1.json": record_text(fields)})
    assert check_record(path, None).faults == ()


def test_blanks_and_the_order_of_keys_do_not_matter_to_a_record(tmp_path: Path) -> None:
    text = json.dumps(dict(reversed(good().items())))
    assert check_run(put(tmp_path, {"a-1.json": text}), None).faults == ()


def test_a_file_that_is_too_large_cannot_be_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = record_text(good())
    put(tmp_path, {"a-1.json": text, "a-2.json": f"{text} "})
    monkeypatch.setattr(_record, "_MAX_SIZE", len(text.encode()))
    (fault,) = check_run(tmp_path, None).faults
    assert (fault.name, fault.checked) == ("a-2.json", False)
    assert fault.text == "it is no file of a size that a record has."


def test_a_file_that_cannot_be_read_cannot_be_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(_file: object, _name: str) -> bytes:
        raise PermissionError(13, "Permission denied")

    put(tmp_path, {"a-1.json": record_text(good())})
    monkeypatch.setattr(_attest, "read_file", refuse)
    checked = check_run(tmp_path, None)
    assert checked.hash is None
    assert checked.faults == (Fault(MANIFEST, "it cannot be read: Permission denied.", False),)
    checked = check_record(tmp_path / "a-1.json", None)
    assert checked.faults == (Fault("a-1.json", "it cannot be read: Permission denied.", False),)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs a named pipe")
def test_a_pipe_does_not_hang(tmp_path: Path) -> None:
    os.mkfifo(tmp_path / "a-1.json")
    (fault,) = check_record(tmp_path / "a-1.json", None).faults
    assert not fault.checked


def test_a_long_record_takes_linear_time(tmp_path: Path, check_linear: Callable[..., None]) -> None:
    def make(size: int) -> Path:
        fields = good()
        entries: list[dict[str, object]] = []
        for _ in range(size):
            previous = digest(entries[-1]) if entries else None
            entries.append({"previous": previous, "text": "x", "type": "message"})
        del fields["hash"]
        fields["events"] = entries
        fields["hash"] = digest(fields)
        return put(tmp_path, {"a-1.json": record_text(fields)})

    def work(folder: Path) -> None:
        assert check_run(folder, None).faults == ()

    check_linear(work, make, 100_000)
