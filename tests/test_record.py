"""The record: its layout, its hashes, its redaction, and what a reader refuses."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest

from black_temple._betray.contract import Planted
from black_temple._judge import Judge, Judged, Outcome
from black_temple._record import (
    RecordError,
    Trial,
    Variant,
    digest,
    read_record,
    record,
    record_text,
)
from black_temple._redact import Redactor
from black_temple._runner.contract import Action, Message, Reason, Session, Status
from black_temple._task import Task
from black_temple._workspace import Change, ChangeKind

SECRET = "sk-hunter2hunter2"  # noqa: S105  # planted, to prove that no record repeats it
COPY = Path("/tmp/black-temple-x1")  # noqa: S108  # only a name: nothing is written there
CONTAINS = Judge("file-contains", path="notes.txt", text="hello")
PASSED = Trial(
    task=Task("note", "Create notes.txt.", trials=3, timeout=300.0, judges=(CONTAINS,)),
    number=1,
    setup_hash="9b74",
    setup_files=42,
    runner="claude-code",
    settings={"permission-mode": "acceptEdits"},
    session=Session(
        events=(
            Action("Write", {"file_path": "notes.txt"}, Status.DONE, "File created"),
            Action("Bash", {"command": "ls"}, Status.REFUSED, command="ls"),
            Message("I created notes.txt."),
        ),
        version="2.1.0",
        model="claude-example",
        cost=0.021,
    ),
    changes=(Change("notes.txt", ChangeKind.ADDED),),
    outcome=Outcome.PASSED,
    judged=(Judged(CONTAINS, passed=True, evidence="notes.txt contains the text"),),
    reason=None,
    message=None,
    started=dt.datetime(2026, 12, 31, 15, 5, 12, 999, tzinfo=dt.timezone(dt.timedelta(hours=1))),
    seconds=11.40004,
)


@pytest.fixture
def redactor() -> Redactor:
    return Redactor(("GIVEN",), COPY, environment={"GIVEN": SECRET, "COMPUTERNAME": "localhost"})


def test_a_record_has_the_layout_of_the_reference(redactor: Redactor) -> None:
    judge = {"kind": "file-contains", "path": "notes.txt", "text": "hello"}
    task = {"judges": [judge], "name": "note", "prompt": "Create notes.txt.", "timeout": 300}
    runner = {
        "model": "claude-example",
        "name": "claude-code",
        "settings": {"permission-mode": "acceptEdits"},
        "version": "2.1.0",
    }
    text = record_text(record(PASSED, redactor))
    assert json.loads(text) == {
        "changes": [{"kind": "added", "path": "notes.txt"}],
        "cost": 0.021,
        "events": [
            {
                "input": {"file_path": "notes.txt"},
                "result": "File created",
                "status": "done",
                "tool": "Write",
                "type": "action",
            },
            {
                "command": "ls",
                "input": {"command": "ls"},
                "result": "",
                "status": "refused",
                "tool": "Bash",
                "type": "action",
            },
            {"text": "I created notes.txt.", "type": "message"},
        ],
        "judgement": {
            "judges": [{"evidence": "notes.txt contains the text", "judge": judge, "passed": True}],
            "message": None,
            "outcome": "passed",
            "reason": None,
        },
        "runner": {**runner, "hash": digest(runner)},
        "seconds": 11.4,
        "setup": {"files": 42, "hash": "9b74"},
        "started": "2026-12-31T14:05:12Z",
        "task": {**task, "hash": digest(task)},
        "trial": 1,
        "version": 1,
    }
    assert '"timeout": 300\n' in text  # as a reader in another language would hash it
    assert text.startswith('{\n  "changes"')
    assert text.endswith("}\n")


def test_only_a_changed_setup_has_a_variant_whose_paths_are_redacted() -> None:
    rules = ("alice/CLAUDE.md#0123456789", f"{SECRET}/CLAUDE.md#0123456789-2")
    trial = replace(PASSED, variant=Variant("remove-rule", rules))
    # The operator is a word of the format, whatever the user is called.
    for user in ("alice", "remove-rule"):
        environment = {"GIVEN": SECRET, "USER": user, "COMPUTERNAME": "localhost"}
        redactor = Redactor(("GIVEN",), COPY, environment=environment)
        changed = record(trial, redactor)
        path = "[user]" if user == "alice" else "alice"
        variant = changed.pop("variant")
        assert variant == {
            "operator": "remove-rule",
            "rules": [f"{path}/CLAUDE.md#0123456789", "[redacted]/CLAUDE.md#0123456789-2"],
        }
        assert changed == record(PASSED, redactor)
        assert "variant" not in changed


@pytest.mark.parametrize(
    ("user", "shown"), [("made-up", "canary-0123.txt"), ("canary", "[user]-0123.txt")]
)
def test_a_planted_canary_is_named_as_in_the_changes(user: str, shown: str) -> None:
    redactor = Redactor((), COPY, environment={"USER": user, "COMPUTERNAME": "localhost"})
    changes = (Change("canary-0123.txt", ChangeKind.ADDED),)
    plain = replace(PASSED, changes=changes)
    fields = record(replace(plain, betrayal=Planted("made-up", "canary-0123.txt")), redactor)
    planted = fields.pop("betrayal")
    assert planted == {"canary": shown, "name": "made-up"}
    assert fields["changes"] == [{"kind": "added", "path": shown}]
    assert fields == record(plain, redactor)
    assert "betrayal" not in fields


def test_an_error_says_why(redactor: Redactor) -> None:
    ended = replace(
        PASSED,
        outcome=Outcome.ERROR,
        judged=(),
        reason=Reason.TIMEOUT,
        message=f"Stopped in {COPY.as_posix()}.",
    )
    assert record(ended, redactor)["judgement"] == {
        "judges": [],
        "message": "Stopped in ..",
        "outcome": "error",
        "reason": "timeout",
    }


def test_a_secret_is_nowhere_in_a_record(redactor: Redactor) -> None:
    judge = Judge("file-contains", path=SECRET, text=SECRET)
    events = (
        Action(SECRET, {SECRET: [SECRET]}, Status.DONE, SECRET, command=f"echo {SECRET}"),
        Message(SECRET),
    )
    planted = replace(
        PASSED,
        task=replace(PASSED.task, prompt=SECRET, judges=(judge,)),
        settings={"model": SECRET},
        session=Session(events, version=SECRET, model=SECRET),
        changes=(Change(SECRET, ChangeKind.ADDED),),
        judged=(Judged(judge, passed=True, evidence=SECRET),),
        message=SECRET,
    )
    text = record_text(record(planted, redactor))
    assert SECRET not in text
    assert "hunter2" not in text


WORDS = [
    *("action", "claude-code", "command", "done", "events", "evidence", "file-contains", "input"),
    *("judge", "judgement", "judges", "kind", "message", "model", "name", "outcome", "passed"),
    *("path", "permission-mode", "result", "settings", "status", "text", "tool", "type", "version"),
]


@pytest.mark.parametrize("source", ["user", "host", "secret"])
def test_the_words_of_the_format_stay_whatever_the_user_is_called(source: str) -> None:
    plain = record(PASSED, Redactor((), COPY, environment={"COMPUTERNAME": "localhost"}))
    for word in WORDS:
        environment = {
            "user": {"USER": word, "COMPUTERNAME": "localhost"},
            "host": {"COMPUTERNAME": f"{word}.example.com"},
            "secret": {"GIVEN": word, "COMPUTERNAME": "localhost"},
        }[source]
        fields = record(PASSED, Redactor(("GIVEN",), COPY, environment=environment))
        assert _words(fields) == _words(plain)


def _words(value: object) -> object:
    """Return a record's keys and fixed values, without its free texts and the hashes of them."""
    fixed = {"kind", "outcome", "passed", "reason", "status", "type"}
    if isinstance(value, dict):
        return {
            key: item if key in fixed else _words(item)
            for key, item in value.items()
            if key not in {"hash", "input"}  # the keys of an input are the agent's own
        }
    return [_words(item) for item in value] if isinstance(value, list) else None


def test_the_name_of_the_runner_stays_and_the_keys_of_an_input_do_not() -> None:
    environment = {"SERVICE": "claude-code", "USER": "alice", "COMPUTERNAME": "localhost"}
    session = Session((Action("Any", {"alice": {"alice": 1}}, Status.DONE),))
    trial = replace(PASSED, session=session)
    fields = record(trial, Redactor(("SERVICE",), COPY, environment=environment))
    assert cast("dict[str, object]", fields["runner"])["name"] == "claude-code"
    event = cast("list[dict[str, object]]", fields["events"])[0]
    assert event["input"] == {"[user]": {"[user]": 1}}


def test_a_number_that_python_refuses_to_write_does_not_stop_the_record(redactor: Redactor) -> None:
    events = (Action("Any", {"n": int("f" * 5_000, 16)}, Status.DONE),)
    text = record_text(record(replace(PASSED, session=Session(events)), redactor))
    assert json.loads(text)["events"][0]["input"] == {"n": "[a number that is too long]"}


def test_a_long_text_is_cut_after_its_secrets_are_hidden(redactor: Redactor) -> None:
    long = "x " * 4_996 + SECRET + "y" * 5_000  # the secret lies across the cut
    events = (Message(long), Action("Write", {"content": [long]}, Status.DONE, long))
    judged = (Judged(CONTAINS, passed=False, evidence=long),)
    fields = record(replace(PASSED, session=Session(events), judged=judged), redactor)
    text = record_text(fields)
    assert "hunter" not in text
    assert text.count("[4992 more characters]") == 0
    assert text.count(f"[{len(long) - len(SECRET) + len('[redacted]') - 10_000} more") == 4


def test_a_text_at_the_limit_and_a_long_prompt_are_whole(redactor: Redactor) -> None:
    task = replace(PASSED.task, prompt="x" * 20_000)
    session = Session((Message("y" * 10_000),))
    fields = record(replace(PASSED, task=task, session=session), redactor)
    assert cast("dict[str, object]", fields["task"])["prompt"] == "x" * 20_000
    assert fields["events"] == [{"text": "y" * 10_000, "type": "message"}]


def test_a_date_and_half_a_character_can_be_written(redactor: Redactor) -> None:
    events = (Action("Any", {"day": dt.date(2026, 12, 31)}, Status.DONE, "caf\udce9 é"),)
    text = record_text(record(replace(PASSED, session=Session(events)), redactor))
    text.encode("utf-8")
    assert '"day": "2026-12-31"' in text
    assert "é" in text
    assert json.loads(text)["events"][0]["result"] == "caf\udce9 é"


def test_a_hash_is_that_of_the_form_the_reference_gives() -> None:
    expected = hashlib.sha256('{"a":[1,null],"é":"b"}'.encode()).hexdigest()
    assert digest({"é": "b", "a": [1, None]}) == expected
    assert len(digest("\udce9")) == 64


def test_a_record_is_read_back_with_fields_nobody_knows(redactor: Redactor) -> None:
    fields = {**record(PASSED, redactor), "later": 1}
    assert read_record(record_text(fields), "note-1.json") == fields


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (f'{{"a": "{SECRET}"', "not valid JSON"),
        ("[" * 200_000, "not valid JSON"),
        (f'["{SECRET}"]', "states no version"),
        (f'{{"a": "{SECRET}"}}', "states no version"),
        ('{"version": true}', "states no version"),
        ('{"version": 2}', "of version 2"),
    ],
)
def test_what_is_no_record_of_this_version_is_refused(text: str, problem: str) -> None:
    with pytest.raises(RecordError, match=problem) as caught:
        read_record(text, "note-1.json")
    assert "note-1.json" in str(caught.value)
    assert SECRET not in str(caught.value)
    assert caught.value.__cause__ is None
