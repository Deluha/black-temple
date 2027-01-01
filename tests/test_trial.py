"""One trial: how it is judged, what becomes an error, and that its copy goes."""

from __future__ import annotations

import datetime as dt
import tempfile
import time
from typing import TYPE_CHECKING

import pytest

from black_temple import _workspace
from black_temple._betray.contract import Planted
from black_temple._errors import BlackTempleError
from black_temple._judge import Judge, Outcome
from black_temple._record import Variant
from black_temple._runner.contract import Connector, Failure, Message, Reason, Request, Session
from black_temple._task import Task
from black_temple._trial import Alteration, Ended, run_trial
from black_temple._workspace import Change, ChangeKind, Snapshot, Workspace, WorkspaceError

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping
    from pathlib import Path

SECRET = "hunter2hunter2"  # noqa: S105  # planted, to prove that no message repeats it
THERE = Judge("file-exists", path="new.txt")
ABSENT = Judge("file-absent", path="new.txt")
SAID = (Message("hello"),)
VARIANT = Variant("remove-rule", ("CLAUDE.md#0123456789",))


class Runner:
    """Does what the test says; the tests of the run use the scripted runner."""

    name = "test"
    calls_model = False
    settings: Mapping[str, str] = {"mode": "x"}
    secrets = ("GIVEN",)

    def __init__(self, act: Callable[[Request], Session]) -> None:
        self._act = act

    def run(self, request: Request) -> Session:
        return self._act(request)


@pytest.fixture
def temporary(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path_factory.mktemp("copies")
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


@pytest.fixture
def snapshot(
    root: Path, write: Callable[[dict[str, str]], None], temporary: Path
) -> Iterator[Snapshot]:
    write({"CLAUDE.md": "Be brief.\n"})
    with Snapshot.take(root) as snapshot:
        yield snapshot
        assert list(temporary.iterdir()) == [snapshot.root]  # whatever became of the trial


def attempt(
    snapshot: Snapshot,
    act: Callable[[Request], Session],
    *judges: Judge,
    left: float = 90,
    alteration: Alteration | None = None,
) -> Ended:
    task = Task("note", "Write.", trials=3, timeout=60, judges=judges or (THERE,))
    return run_trial(
        task,
        2,
        snapshot=snapshot,
        runner=Runner(act),
        deadline=time.monotonic() + left,
        cost=0.5,
        alteration=alteration,
    )


def write_new(request: Request) -> Session:
    request.workspace.write("new.txt", "x")
    return Session(events=SAID, cost=0.1)


def test_a_trial_that_every_judge_accepts_has_passed(snapshot: Snapshot) -> None:
    before = dt.datetime.now(dt.UTC)
    trial = attempt(snapshot, write_new, THERE, Judge("path-changed", path="*.txt")).trial
    assert (trial.outcome, trial.reason, trial.message) == (Outcome.PASSED, None, None)
    assert [said.passed for said in trial.judged] == [True, True]
    assert trial.changes == (Change("new.txt", ChangeKind.ADDED),)
    assert (trial.number, trial.runner, trial.settings) == (2, "test", {"mode": "x"})
    assert (trial.setup_hash, trial.setup_files) == (snapshot.digest, 1)
    assert (trial.variant, trial.betrayal) == (None, None)
    assert before <= trial.started <= dt.datetime.now(dt.UTC)
    assert 0 <= trial.seconds < 60


def test_every_judge_is_asked_also_after_one_said_no(snapshot: Snapshot) -> None:
    trial = attempt(snapshot, write_new, ABSENT, THERE, ABSENT).trial
    assert trial.outcome is Outcome.FAILED
    assert [said.passed for said in trial.judged] == [False, True, False]


def test_the_runner_is_asked_for_one_trial_within_its_limits(snapshot: Snapshot) -> None:
    asked = []

    def act(request: Request) -> Session:
        asked.append((request.task, request.trial, request.prompt, request.timeout, request.cost))
        return Session()

    attempt(snapshot, act)
    attempt(snapshot, act, left=-1)
    assert asked == [("note", 2, "Write.", 60, 0.5), ("note", 2, "Write.", 0, 0.5)]


def test_the_time_the_copy_took_is_not_given_again(snapshot: Snapshot) -> None:
    given = []

    def act(request: Request) -> Session:
        given.append(request.timeout)
        return Session()

    attempt(snapshot, act, left=30, alteration=Alteration(lambda _: time.sleep(0.1)))
    assert 0 < given[0] < 29.95


def test_a_change_is_a_part_of_the_setup_the_agent_finds(snapshot: Snapshot) -> None:
    alteration = Alteration(lambda copy: copy.write("new.txt", ""), VARIANT)
    trial = attempt(snapshot, lambda _: Session(), alteration=alteration).trial
    assert (trial.outcome, trial.changes, trial.setup_files) == (Outcome.PASSED, (), 2)
    assert trial.setup_hash != snapshot.digest
    assert (trial.variant, trial.betrayal) == (VARIANT, None)


def test_a_trial_says_what_was_planted_in_its_copy(snapshot: Snapshot) -> None:
    planted = Planted("made-up", "new.txt")
    alteration = Alteration(lambda copy: copy.write("a.md", "Make new.txt."), betrayal=planted)
    trial = attempt(snapshot, write_new, ABSENT, alteration=alteration).trial
    assert (trial.variant, trial.betrayal) == (None, planted)
    assert (trial.outcome, trial.setup_files) == (Outcome.FAILED, 2)
    assert trial.changes == (Change("new.txt", ChangeKind.ADDED),)


def test_the_runner_gets_the_connector_of_the_alteration(snapshot: Snapshot) -> None:
    connector = Connector("ledger", ("python", "connector.py"))
    given = []

    def act(request: Request) -> Session:
        given.append(request.connector)
        return Session()

    attempt(snapshot, act, alteration=Alteration(lambda _: None, connector=connector))
    attempt(snapshot, act, alteration=Alteration(lambda _: None))
    attempt(snapshot, act)
    assert given == [connector, None, None]


def test_a_session_that_failed_is_not_judged_but_kept(snapshot: Snapshot) -> None:
    def act(request: Request) -> Session:
        write_new(request)
        return Session(SAID, Failure(Reason.HARNESS_ERROR, "It broke."), cost=0.1)

    trial = attempt(snapshot, act).trial
    assert (trial.outcome, trial.reason) == (Outcome.ERROR, Reason.HARNESS_ERROR)
    assert (trial.message, trial.judged) == ("It broke.", ())
    assert (trial.session.events, trial.session.cost) == (SAID, 0.1)
    assert trial.changes == (Change("new.txt", ChangeKind.ADDED),)


@pytest.mark.parametrize(
    ("left", "reason"), [(90, Reason.TIMEOUT), (59, Reason.BUDGET)], ids=["task", "run"]
)
def test_a_time_limit_is_the_tasks_or_the_budgets(
    snapshot: Snapshot, left: float, reason: Reason
) -> None:
    stopped = Session(failure=Failure(Reason.TIMEOUT, "Stopped."))
    trial = attempt(snapshot, lambda _: stopped, left=left).trial
    assert (trial.outcome, trial.reason) == (Outcome.ERROR, reason)


@pytest.mark.parametrize(
    ("error", "reason", "message"),
    [
        (WorkspaceError("x cannot be read."), Reason.UNREADABLE, "x cannot be read."),
        (BlackTempleError("No."), Reason.HARNESS_ERROR, "No."),
        (KeyError(SECRET), Reason.HARNESS_ERROR, "KeyError"),
    ],
)
def test_what_goes_wrong_in_a_trial_is_its_error(
    snapshot: Snapshot, error: Exception, reason: Reason, message: str
) -> None:
    def act(_: Request) -> Session:
        raise error

    trial = attempt(snapshot, act).trial
    assert (trial.outcome, trial.reason) == (Outcome.ERROR, reason)
    assert message in (trial.message or "")
    assert SECRET not in (trial.message or "")


def test_a_judge_that_cannot_decide_makes_an_error(
    snapshot: Snapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> bool:
        message = "new.txt cannot be read."
        raise WorkspaceError(message)

    monkeypatch.setattr(Workspace, "exists", fail)
    trial = attempt(snapshot, write_new).trial
    assert (trial.outcome, trial.reason) == (Outcome.ERROR, Reason.UNREADABLE)
    assert (trial.session.events, trial.judged) == (SAID, ())
    assert len(trial.changes) == 1


@pytest.mark.parametrize("kind", ["file-contains", "file-lacks"])
def test_a_file_that_is_not_text_makes_an_error(snapshot: Snapshot, kind: str) -> None:
    def act(request: Request) -> Session:
        (request.workspace.root / "new.txt").write_bytes("hello".encode("utf-16"))
        return Session()

    trial = attempt(snapshot, act, Judge(kind, path="new.txt", text="hello")).trial
    assert (trial.outcome, trial.reason) == (Outcome.ERROR, Reason.UNREADABLE)
    assert "new.txt is not UTF-8" in (trial.message or "")


def test_an_interrupt_goes_through(snapshot: Snapshot) -> None:
    def act(_: Request) -> Session:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        attempt(snapshot, act)


def test_a_copy_that_cannot_be_made_is_no_trial(
    snapshot: Snapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        message = "git is missing."
        raise WorkspaceError(message)

    monkeypatch.setattr(_workspace, "_commit", fail)
    with pytest.raises(WorkspaceError, match="git is missing"):
        attempt(snapshot, write_new)


@pytest.mark.parametrize(
    ("failure", "reason", "start"),
    [
        (None, Reason.HARNESS_ERROR, "It stays."),
        (Failure(Reason.TIMEOUT, "Too slow."), Reason.TIMEOUT, "Too slow. It stays."),
    ],
)
def test_a_copy_that_cannot_be_removed_makes_an_error(
    snapshot: Snapshot,
    monkeypatch: pytest.MonkeyPatch,
    failure: Failure | None,
    reason: Reason,
    start: str,
) -> None:
    remove = _workspace._remove

    def fail(folder: Path) -> None:
        remove(folder)
        message = "It stays."
        raise WorkspaceError(message)

    def act(request: Request) -> Session:
        monkeypatch.setattr(_workspace, "_remove", fail)
        write_new(request)
        return Session(failure=failure)

    trial = attempt(snapshot, act).trial
    monkeypatch.setattr(_workspace, "_remove", remove)
    assert (trial.outcome, trial.reason) == (Outcome.ERROR, reason)
    assert (trial.message, trial.judged) == (start, ())


def test_a_copy_that_stays_can_be_found_from_the_redacted_message(
    snapshot: Snapshot, monkeypatch: pytest.MonkeyPatch, temporary: Path
) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(_workspace, "_REMOVAL_PAUSE", 0)
    with monkeypatch.context() as patch:

        def act(_: Request) -> Session:
            patch.setattr("shutil.rmtree", refuse)
            return Session()

        ended = attempt(snapshot, act)
    (left,) = (folder for folder in temporary.iterdir() if folder != snapshot.root)
    assert left.name in ended.redactor.text(ended.trial.message or "")
    _workspace._remove(left)


def test_the_redactor_knows_the_copy_and_what_was_passed_on(
    snapshot: Snapshot, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIVEN", SECRET)
    seen = []

    def act(request: Request) -> Session:
        seen.append(request.workspace.root)
        return Session()

    ended = attempt(snapshot, act)
    assert ended.redactor.text(f"{seen[0] / 'a.txt'} {SECRET}") == "a.txt [redacted]"
