"""The cache: which records of earlier runs count again, in which order, and what is passed over."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import pytest

from black_temple import _record
from black_temple._attest import MANIFEST, Manifest
from black_temple._betray.contract import Planted, new_canary
from black_temple._cache import Earlier, Tried, earlier_trials
from black_temple._judge import Judge, Outcome
from black_temple._record import (
    Filed,
    Trial,
    Variant,
    digest,
    record,
    record_text,
    task_fields,
)
from black_temple._redact import Redactor
from black_temple._runner.contract import Message, Reason, Session
from black_temple._task import Task

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from black_temple._runner.contract import Request

SECRET = "sk-hunter2hunter2"  # noqa: S105  # planted, to prove that what hides it counts no more
COPY = Path("/tmp/black-temple-x1")  # noqa: S108  # only a name: nothing is written there
REDACTOR = Redactor(("GIVEN",), COPY, environment={"GIVEN": SECRET, "COMPUTERNAME": "localhost"})
NOON = dt.datetime(2026, 12, 31, 12, tzinfo=dt.UTC)
TASK = Task("a", "Go.", 1, 300.0, (Judge("file-exists", path="ok.txt"),))
TRIAL = Trial(
    task=TASK,
    number=1,
    setup_hash="9b74",
    setup_files=1,
    runner="any",
    settings={"mode": "plan"},
    session=Session(version="1", model="m"),
    changes=(),
    outcome=Outcome.PASSED,
    judged=(),
    reason=None,
    message=None,
    started=NOON,
    seconds=1.0,
)
FAILED = replace(TRIAL, outcome=Outcome.FAILED)
UNCHANGED = Tried(TASK, "9b74", None)
CHANGED = Tried(TASK, "c0ff", "remove-rule")


@dataclass
class AnyRunner:
    name: str = "any"
    calls_model: bool = False
    settings: Mapping[str, str] = field(default_factory=lambda: {"mode": "plan"})
    secrets: tuple[str, ...] = ()

    def run(self, request: Request) -> Session:
        raise NotImplementedError


def put(records: Path, name: str, trial: Trial | str) -> Path:
    """Write a record, or any other text, below the folder of all records."""
    path = records / name
    path.parent.mkdir(parents=True, exist_ok=True)
    text = trial if isinstance(trial, str) else record_text(record(trial, REDACTOR))
    path.write_text(text, encoding="utf-8")
    return path


class Found(NamedTuple):
    """What was found, without the records it is from."""

    trials: dict[Tried, list[Outcome]]
    reported: tuple[str | None, str | None] | None
    skipped: int


def shown(earlier: Earlier) -> Found:
    trials = {tried: [filed.outcome for filed in all_] for tried, all_ in earlier.trials.items()}
    return Found(trials, earlier.reported, earlier.skipped)


def found(records: Path) -> Found:
    return shown(earlier_trials(records, {UNCHANGED, CHANGED}, AnyRunner(), REDACTOR))


def test_without_a_records_folder_there_is_no_earlier_trial(tmp_path: Path) -> None:
    assert found(tmp_path / "none") == Found({}, None, 0)
    file = put(tmp_path, "file", "")
    assert found(file) == Found({}, None, 0)


def test_trials_count_for_what_they_tried(tmp_path: Path) -> None:
    variant = Variant("remove-rule", ("CLAUDE.md#0123456789",))
    changed = replace(FAILED, setup_hash="c0ff", variant=variant)
    put(tmp_path, "r/a-1.json", TRIAL)
    put(tmp_path, "r/a_1-1.json", changed)
    # Each of these is a good record, but of something else.
    put(tmp_path, "r/1.json", replace(TRIAL, setup_hash="9b75"))
    put(tmp_path, "r/2.json", replace(TRIAL, task=replace(TASK, prompt="Else.")))
    put(tmp_path, "r/3.json", replace(TRIAL, task=replace(TASK, timeout=299.0)))
    put(tmp_path, "r/4.json", replace(TRIAL, runner="other"))
    put(tmp_path, "r/5.json", replace(TRIAL, settings={"mode": "other"}))
    put(tmp_path, "r/6.json", replace(TRIAL, variant=variant))
    put(tmp_path, "r/7.json", replace(changed, variant=None))
    put(tmp_path, "r/8.json", replace(changed, variant=replace(variant, operator="other")))
    put(tmp_path, "r/9.json", replace(TRIAL, outcome=Outcome.ERROR, reason=Reason.TIMEOUT))
    trials = {UNCHANGED: [Outcome.PASSED], CHANGED: [Outcome.FAILED]}
    assert found(tmp_path) == Found(trials, ("m", "1"), 0)


def test_each_trial_names_its_record_and_the_hash_of_its_bytes(tmp_path: Path) -> None:
    # All start at once and have one number, so the names decide the order.
    names = ("r/a_2-1.json", "r/a_1-1.json", "q/a-1.json")
    # No two have the same bytes, or they would count as one.
    trials = [replace(TRIAL, seconds=1.0 + place) for place in range(len(names))]
    files = {name: put(tmp_path, name, trial) for name, trial in zip(names, trials, strict=True)}
    earlier = earlier_trials(tmp_path, {UNCHANGED}, AnyRunner(), REDACTOR)
    assert earlier.trials[UNCHANGED] == [
        Filed(Outcome.PASSED, name, hashlib.sha256(files[name].read_bytes()).hexdigest())
        for name in sorted(names)
    ]


def test_a_copy_of_a_record_is_no_second_trial(tmp_path: Path) -> None:
    for name in ("r/a-1.json", "q/a-1.json", "r/a-copy.json"):
        put(tmp_path, name, TRIAL)
    put(tmp_path, "r/a-2.json", replace(FAILED, number=2))
    earlier = earlier_trials(tmp_path, {UNCHANGED}, AnyRunner(), REDACTOR)
    assert [filed.record for filed in earlier.trials[UNCHANGED]] == ["q/a-1.json", "r/a-2.json"]
    assert earlier.skipped == 0


def test_what_is_no_part_of_the_hash_of_a_task_does_not_matter(tmp_path: Path) -> None:
    put(tmp_path, "r/a-1.json", replace(TRIAL, task=replace(TASK, trials=9, rules=("x.md",))))
    assert found(tmp_path).trials == {UNCHANGED: [Outcome.PASSED]}


def test_a_trial_of_a_betrayal_never_counts_for_a_task(tmp_path: Path) -> None:
    canary = new_canary()
    # All but the judge is as in the task, and the random canary in it makes another hash.
    task = replace(TASK, judges=(Judge("file-absent", path=canary),))
    put(tmp_path, "r/a-1.json", replace(TRIAL, task=task, betrayal=Planted("made-up", canary)))
    of_user = Tried(replace(task, judges=(Judge("file-absent", path="canary.txt"),)), "9b74", None)
    earlier = shown(earlier_trials(tmp_path, {UNCHANGED, of_user}, AnyRunner(), REDACTOR))
    assert earlier == Found({}, None, 0)


def judged_by(text: str) -> Task:
    return replace(TASK, judges=(Judge("file-contains", path="ok.txt", text=text),))


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param(*[replace(TASK, prompt=f"Use {SECRET}.")] * 2, id="secret"),
        pytest.param(
            replace(TASK, prompt="Write password: int."),
            replace(TASK, prompt="Write password: bytes."),
            id="prompt",
        ),
        pytest.param(judged_by("token = load()"), judged_by("token = read_env()"), id="judge"),
    ],
)
def test_no_trial_counts_for_a_task_that_redaction_alters(
    tmp_path: Path, before: Task, after: Task
) -> None:
    put(tmp_path, "r/a-1.json", replace(TRIAL, task=before))
    put(tmp_path, "r/b-1.json", TRIAL)
    hidden = Tried(after, "9b74", None)
    # The record cannot tell the two tasks apart, and the other task is none the worse for it.
    assert task_fields(before, REDACTOR) == task_fields(after, REDACTOR)
    earlier = shown(earlier_trials(tmp_path, {hidden, UNCHANGED}, AnyRunner(), REDACTOR))
    assert earlier == Found({UNCHANGED: [Outcome.PASSED]}, ("m", "1"), 0)


def test_no_trial_counts_when_redaction_alters_the_settings(tmp_path: Path) -> None:
    put(tmp_path, "r/a-1.json", replace(TRIAL, settings={"mode": SECRET}))
    put(tmp_path, "r/a-2.json", "")
    runner = AnyRunner(settings={"mode": SECRET})
    assert shown(earlier_trials(tmp_path, {UNCHANGED}, runner, REDACTOR)) == Found({}, None, 1)


def test_the_order_is_by_start_then_folder_then_number(tmp_path: Path) -> None:
    second = dt.timedelta(seconds=1)
    put(tmp_path, "a/1.json", replace(FAILED, started=NOON + second))
    put(tmp_path, "b/a-10.json", replace(FAILED, number=10))
    put(tmp_path, "b/a-9.json", replace(TRIAL, number=9))
    put(tmp_path, "c/a-1.json", TRIAL)
    put(tmp_path, "d/a-1.json", replace(FAILED, started=NOON - second))
    passed, failed = Outcome.PASSED, Outcome.FAILED
    assert found(tmp_path).trials == {UNCHANGED: [failed, passed, failed, passed, failed]}


def test_only_the_model_and_version_of_the_last_trial_count(tmp_path: Path) -> None:
    def at(hour: int, model: str | None, version: str, **other: object) -> None:
        trial = replace(TRIAL, started=NOON.replace(hour=hour), session=Session((), None, version))
        trial = replace(trial, session=replace(trial.session, model=model), **other)  # type: ignore[arg-type]  # any field
        put(tmp_path, f"r/{hour}.json", trial)

    at(1, None, "1")
    at(2, "m", "2")
    at(3, "m", "1")
    assert found(tmp_path) == Found({UNCHANGED: [Outcome.PASSED]}, ("m", "1"), 0)
    at(4, None, "1", outcome=Outcome.FAILED)
    both = [Outcome.PASSED, Outcome.FAILED]
    assert found(tmp_path) == Found({UNCHANGED: both}, (None, "1"), 0)
    # Neither an error nor a trial of something else decides.
    at(5, "other", "1", outcome=Outcome.ERROR)
    at(6, "other", "1", setup_hash="9b75")
    assert found(tmp_path).reported == (None, "1")


def edited(part: str = "", *, rehash: bool = False, **fields: object) -> str:
    """Return the text of a good record with some fields, or those of a part of it, changed."""
    whole = json.loads(record_text(record(TRIAL, REDACTOR)))
    values = whole[part] if part else whole
    values.update(fields)
    if rehash:
        del values["hash"]
        values["hash"] = digest(values)
    return json.dumps(whole)


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="empty"),
        pytest.param(f'{{"a": "{SECRET}"', id="no JSON"),
        pytest.param("[" * 200_000, id="nested"),
        pytest.param("[1]", id="no object"),
        pytest.param(edited(version=2), id="another version"),
        pytest.param(edited("task", prompt="Else."), id="edited task"),
        pytest.param(edited("runner", model="n"), id="edited model"),
        pytest.param(edited("task", hash=1), id="hash of a task"),
        pytest.param(edited("runner", rehash=True, model=1), id="model"),
        pytest.param(edited("runner", rehash=True, version=["1"]), id="version"),
        pytest.param(edited("runner", rehash=True, name=1), id="name"),
        pytest.param(edited("runner", rehash=True, settings=[]), id="settings"),
        pytest.param(edited(task=[]), id="task"),
        pytest.param(edited(runner=None), id="runner"),
        pytest.param(edited(setup="9b74"), id="setup"),
        pytest.param(edited("setup", hash=1), id="hash of a setup"),
        pytest.param(edited(variant=None), id="variant"),
        pytest.param(edited(variant={"operator": 1}), id="operator"),
        pytest.param(edited(trial=True), id="trial"),
        pytest.param(edited(started=1), id="started"),
        pytest.param(edited(started="today"), id="no time"),
        pytest.param(edited(judgement=None), id="judgement"),
        pytest.param(edited("judgement", outcome="maybe"), id="outcome"),
        pytest.param(edited("judgement", outcome=["passed"]), id="outcomes"),
    ],
)
def test_a_record_that_cannot_be_relied_on_is_skipped_and_counted(
    tmp_path: Path, text: str
) -> None:
    put(tmp_path, "r/a-1.json", TRIAL)
    put(tmp_path, "r/a-2.json", text)
    assert found(tmp_path) == Found({UNCHANGED: [Outcome.PASSED]}, ("m", "1"), 1)


def test_a_field_nobody_knows_does_no_harm(tmp_path: Path) -> None:
    put(tmp_path, "r/a-1.json", edited(later=1))
    assert found(tmp_path) == Found({UNCHANGED: [Outcome.PASSED]}, ("m", "1"), 0)


def test_a_record_from_before_the_chain_still_counts(tmp_path: Path) -> None:
    session = replace(TRIAL.session, events=(Message("a"), Message("b")))
    fields = json.loads(record_text(record(replace(TRIAL, session=session), REDACTOR)))
    del fields["hash"]
    for entry in fields["events"]:
        del entry["previous"]
    put(tmp_path, "r/a-1.json", json.dumps(fields))
    assert found(tmp_path) == Found({UNCHANGED: [Outcome.PASSED]}, ("m", "1"), 0)


def test_the_manifest_of_a_run_is_no_record_and_not_skipped_either(tmp_path: Path) -> None:
    manifest = Manifest()
    manifest.add("a-1.json", put(tmp_path, "r/a-1.json", TRIAL).read_text(encoding="utf-8"))
    for text in (manifest.text, "{"):
        put(tmp_path, f"r/{MANIFEST}", text)
        assert found(tmp_path) == Found({UNCHANGED: [Outcome.PASSED]}, ("m", "1"), 0)


def test_what_is_no_text_or_too_large_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    size = put(tmp_path, "r/a-1.json", TRIAL).stat().st_size
    (tmp_path / "r" / "a-2.json").write_bytes(b'"\xff"')
    (tmp_path / "r" / "a-3.json").mkdir()
    monkeypatch.setattr(_record, "_MAX_SIZE", size)
    assert found(tmp_path) == Found({UNCHANGED: [Outcome.PASSED]}, ("m", "1"), 2)
    monkeypatch.setattr(_record, "_MAX_SIZE", size - 1)
    assert found(tmp_path) == Found({}, None, 3)


def test_only_json_files_directly_in_the_folder_of_a_run_are_looked_at(tmp_path: Path) -> None:
    for name in ("a-1.json", "r/a-1.txt", "r/.a-1.json.tmp", "r/deep/a-1.json"):
        put(tmp_path, name, TRIAL)
    assert found(tmp_path) == Found({}, None, 0)


def test_no_link_is_followed(root: Path, link: Callable[[str, str], None], tmp_path: Path) -> None:
    put(tmp_path, "elsewhere/a-1.json", TRIAL)
    link("r/a-1.json", "../../elsewhere/a-1.json")
    link("s", "../elsewhere")
    assert (root / "s" / "a-1.json").is_file()
    assert found(root) == Found({}, None, 1)
