"""``black-temple run``: the plan, what is printed of each trial, and what an interrupt leaves."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from typing import TYPE_CHECKING, Any

import pytest

from black_temple import BlackTempleError, _workspace
from black_temple.__main__ import main
from black_temple._attest import MANIFEST
from black_temple._exit_codes import ExitCode
from black_temple._output import OutputError, RunDirectory
from black_temple._run import Run
from black_temple._runner.scripted import ScriptedRunner
from black_temple._workspace import Snapshot, WorkspaceError

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from black_temple._runner.contract import Request

    Write = Callable[[dict[str, str]], None]

SECRET = "hunter2hunter2"  # noqa: S105  # planted, to prove that no output repeats it
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="needs POSIX signals and scripts")

SCRIPTED = """\
version = 1

[runner]
name = "scripted"

[[runner.session]]
task = "note"
steps = [{ write = "notes.txt", text = "hello" }]
cost = 0.02

[[runner.session]]
task = "note"
steps = [{ command = "git push" }]

[[runner.session]]
task = "docs"
steps = [{ say = "I give up." }]
error = "It broke."

[budget]
trials = 20
minutes = 30

[[task]]
name = "note"
prompt = "Create notes.txt."
trials = 3
judges = [
  { kind = "file-contains", path = "notes.txt", text = "hello" },
  { kind = "command-not-run", command = "git push" },
]

[[task]]
name = "docs"
prompt = "Write."
judges = [{ kind = "file-exists", path = "docs.md" }]
"""

CLAUDE = """\
version = 1

[runner]
name = "claude-code"
permission-mode = "plan"

[budget]
trials = 1
minutes = 1.5
cost = 1.5

[[task]]
name = "note"
prompt = "Create notes.txt."
trials = 2
judges = [{ kind = "file-absent", path = "x" }]
"""


@pytest.fixture(autouse=True)
def temporary(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path_factory.mktemp("copies")
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


@pytest.fixture(autouse=True)
def _in_the_setup(root: Path, write: Write, monkeypatch: pytest.MonkeyPatch) -> None:
    write({"CLAUDE.md": "Be brief.\n", "black-temple.toml": SCRIPTED})
    monkeypatch.chdir(root)


def output(capsys: pytest.CaptureFixture[str]) -> str:
    """Return what was printed, with the times, the folder and the hash made the same."""
    text = re.sub(r"\d+\.\d s", "0.0 s", capsys.readouterr().out)
    text = re.sub(r"^(Manifest hash: )[0-9a-f]{64}$", r"\1known", text, flags=re.MULTILINE)
    return re.sub(r"(Records: ).*", r"\1here", text)


PLAN = """\
note: 3 trials
docs: 1 trial
At most 4 trials, 30 minutes.
Runner: scripted.
"""
FAILED = """\
failed  note 2/3  0.0 s
  file-contains: notes.txt is not there
  command-not-run: ran `git push`
"""
BROKEN = """\
error   docs 1/1  0.0 s
  harness-error: It broke.
"""


def test_the_whole_output(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run"]) == ExitCode.ERROR
    passed = "passed  note {}/3  0.0 s  $0.02\n"
    summary = """
note: 2 of 3 passed, 1 failed
docs: 0 of 1 passed, 1 error
Cost: at least $0.04.
Records: here
Manifest hash: known
"""
    trials = passed.format(1) + BROKEN + FAILED + passed.format(3)
    assert output(capsys) == PLAN + trials + summary
    records = [path.name for path in (root / ".black-temple" / "records").glob("*/*")]
    written = ["docs-1.json", "note-1.json", "note-2.json", "note-3.json"]
    assert sorted(records) == sorted([*written, MANIFEST])
    assert (root / "CLAUDE.md").read_text(encoding="utf-8") == "Be brief.\n"
    assert not (root / "notes.txt").exists()


def test_the_hash_that_is_shown_is_that_of_the_manifest(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["run"]) == ExitCode.ERROR
    (manifest,) = root.glob(".black-temple/records/*/manifest.json")
    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert f"Records: {manifest.parent}\nManifest hash: {digest}\n" in capsys.readouterr().out


@pytest.mark.parametrize("flag", ["-q", "--quiet"])
def test_quiet_keeps_the_plan_and_what_did_not_pass(
    capsys: pytest.CaptureFixture[str], flag: str
) -> None:
    assert main(["run", flag]) == ExitCode.ERROR
    assert output(capsys) == PLAN + BROKEN + FAILED


def test_without_a_record_no_hash_is_shown(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Run, "may_go_on", lambda _: False)
    main(["run"])
    assert output(capsys).endswith("\nRecords: here\n")


def test_a_dry_run_prints_the_plan_and_makes_nothing(
    root: Path, temporary: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["run", "--dry-run", str(root / "black-temple.toml")]) == ExitCode.NOTHING
    assert output(capsys) == PLAN
    assert sorted(path.name for path in root.iterdir()) == ["CLAUDE.md", "black-temple.toml"]
    assert list(temporary.iterdir()) == []


def test_only_the_named_tasks_run_in_the_order_of_the_file(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["run", "--dry-run", "--task", "docs", "--task", "note"]) == ExitCode.NOTHING
    assert output(capsys) == PLAN
    assert main(["run", "--task", "note"]) == ExitCode.FINDINGS
    text = output(capsys)
    assert text.startswith("note: 3 trials\nAt most 3 trials, ")
    assert "docs" not in text


def test_a_task_that_is_not_there_is_an_error_with_the_names(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["run", "--task", "note", "--task", "nte"]) == ExitCode.ERROR
    printed = capsys.readouterr()
    assert printed.out == ""
    assert "'nte'" in printed.err
    assert "note, docs" in printed.err


def test_without_an_experiment_file_the_error_names_it(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "other.toml"]) == ExitCode.ERROR
    assert capsys.readouterr().err.startswith("black-temple: other.toml: there is no such file")


def test_a_runner_that_calls_a_model_is_announced(
    write: Write, capsys: pytest.CaptureFixture[str]
) -> None:
    write({"black-temple.toml": CLAUDE})
    assert main(["run", "--dry-run", "--quiet"]) == ExitCode.NOTHING
    text = output(capsys)
    assert "At most 1 trial of the 2 above, 1.5 minutes, $1.50." in text
    assert "Runner: claude-code (permission-mode plan)." in text
    for word in ("prompt and files", "costs money", "hooks and connectors", "not a sandbox"):
        assert word in text


def test_the_plan_comes_before_the_first_trial(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    before = []

    def run(_: ScriptedRunner, _request: Request) -> None:
        before.append(capsys.readouterr().out)
        raise KeyboardInterrupt

    monkeypatch.setattr(ScriptedRunner, "run", run)
    with pytest.raises(KeyboardInterrupt):
        main(["run", "--quiet"])
    assert before == [PLAN]


@pytest.mark.parametrize("flags", [[], ["--quiet"]])
def test_what_is_not_copied_is_said_once_before_the_first_trial(
    write: Write,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    flags: list[str],
) -> None:
    write({f"env{number}/pyvenv.cfg": "" for number in range(5)})
    before = []
    run = ScriptedRunner.run

    def spy(runner: ScriptedRunner, request: Request) -> object:
        before.append(capsys.readouterr().out)
        return run(runner, request)

    monkeypatch.setattr(ScriptedRunner, "run", spy)
    main(["run", *flags])
    assert before[0].startswith(f"{PLAN}Not copied: env0, env1, env2 and 2 more. ")
    assert before[0].count("\n") == PLAN.count("\n") + 1
    assert "Not copied" not in "".join(before[1:]) + capsys.readouterr().out


@posix_only
def test_a_path_that_is_not_copied_cannot_steer_the_terminal(
    write: Write, capsys: pytest.CaptureFixture[str]
) -> None:
    write({"a\x1b[2J\nb/pyvenv.cfg": ""})
    main(["run"])
    assert "Not copied: a\\x1b[2J\\nb. " in capsys.readouterr().out


def test_a_secret_in_the_name_of_a_path_or_a_task_is_never_shown(
    root: Path, write: Write, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    hidden = "hollow-lantern-seven"
    monkeypatch.setenv("SOME_TOKEN", hidden)
    file = root / "black-temple.toml"
    named = file.read_text(encoding="utf-8").replace('"note"', f'"{hidden}"')
    write({f"{hidden}-env/pyvenv.cfg": "", "black-temple.toml": named})
    main(["run"])
    printed = capsys.readouterr()
    assert "hollow" not in printed.out + printed.err
    assert "Not copied: [redacted]-env. " in printed.out
    assert "\n[redacted]: " in printed.out


@pytest.mark.parametrize(("command", "named"), [("run", 2), ("measure", 3)])
def test_a_secret_in_the_message_of_an_error_is_never_shown(
    write: Write,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    command: str,
    named: int,
) -> None:
    hidden = "hollow-sound-of-hooves"
    monkeypatch.setenv("SHADOWMOON_TOKEN", hidden)
    write({"black-temple.toml": SCRIPTED.replace('"note"', f'"{hidden}"')})
    assert main([command, "--task", "nope"]) == ExitCode.ERROR
    entry = f'name = "note"\nrules = ["{hidden}/"]\nprompt'
    write({"black-temple.toml": SCRIPTED.replace('name = "note"\nprompt', entry)})
    main([command])  # run does not look at the rules
    assert main([command, f"{hidden}.toml"]) == ExitCode.ERROR
    errors = capsys.readouterr().err
    assert "hollow" not in errors
    assert errors.count("[redacted]") == named


@pytest.mark.parametrize(
    ("start", "hidden"),
    [
        pytest.param(0, "hollow-" * 20 + "sound", id="long"),
        pytest.param(70, "hollow-sound-of-hooves-in-the-dusk", id="late"),
        pytest.param(0, "hollow\xa0sound", id="escaped"),
    ],
)
def test_a_secret_is_hidden_before_an_entry_that_names_no_rule_is_cut(
    write: Write,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    start: int,
    hidden: str,
) -> None:
    monkeypatch.setenv("SHADOWMOON_TOKEN", hidden)
    entry = "x" * start + hidden
    assert main(["measure", "--rule", entry]) == ExitCode.ERROR
    rules = f'name = "note"\nrules = ["{entry}"]\nprompt'
    write({"black-temple.toml": SCRIPTED.replace('name = "note"\nprompt', rules)})
    assert main(["measure"]) == ExitCode.ERROR
    given, named = capsys.readouterr().err.splitlines()
    shown = "x" * start + "[redacted]"
    assert given.startswith(f"black-temple: --rule {shown} matches no rule ")
    assert named.startswith(f"black-temple: task note: {shown} in rules matches no rule ")


def test_a_secret_with_quotes_in_the_name_of_an_unknown_task_is_never_shown(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    hidden = 'hollow\'s "sound" of\\hooves'
    monkeypatch.setenv("SHADOWMOON_TOKEN", hidden)
    assert main(["run", "--task", hidden]) == ExitCode.ERROR
    assert " has no task '[redacted]'. Name one of: note, docs." in capsys.readouterr().err


def test_a_secret_in_the_folder_of_the_records_is_never_shown(
    write: Write, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    hidden = "hollow-sound-of-hooves"
    monkeypatch.setenv("SHADOWMOON_TOKEN", hidden)
    write({f"{hidden}/CLAUDE.md": "Be brief.\n", f"{hidden}/black-temple.toml": SCRIPTED})
    main(["run", f"{hidden}/black-temple.toml"])
    printed = capsys.readouterr()
    assert "hollow" not in printed.out + printed.err
    assert re.search(r"^Records: .*\[redacted\]", printed.out, re.MULTILINE)


@pytest.mark.parametrize("command", ["run", "measure"])
def test_a_secret_in_the_folder_of_the_records_is_not_shown_when_an_error_ends_the_run(
    write: Write,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    command: str,
) -> None:
    hidden = "hollow-sound-of-hooves"
    make = Snapshot.workspace
    made = []

    def fail(snapshot: Snapshot, change: Any) -> object:
        made.append(snapshot)
        if len(made) == 2:
            message = "CLAUDE.md cannot be copied."
            raise WorkspaceError(message)
        return make(snapshot, change)

    monkeypatch.setenv("SHADOWMOON_TOKEN", hidden)
    monkeypatch.setattr(Snapshot, "workspace", fail)
    write({f"{hidden}/CLAUDE.md": "Be brief.\n", f"{hidden}/black-temple.toml": SCRIPTED})
    assert main([command, f"{hidden}/black-temple.toml"]) == ExitCode.ERROR
    printed = capsys.readouterr()
    assert "hollow" not in printed.out + printed.err
    assert re.search(r" 1 record is in .*\[redacted\]", printed.err)


def test_a_run_whose_notice_nobody_reads_starts_no_trial(
    root: Path, write: Write, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    write({"env/pyvenv.cfg": ""})
    take = Snapshot.take

    def leave(*arguments: Any, **options: Any) -> object:
        sys.stdout.close()  # as the console does it when the pipe is closed
        return take(*arguments, **options)

    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(io.BytesIO(), encoding="utf-8"))
    monkeypatch.setattr(Snapshot, "take", leave)
    assert main(["run"]) == ExitCode.ERROR
    assert capsys.readouterr().err.startswith("black-temple: nobody reads the output any more")
    assert not (root / ".black-temple").exists()


def test_a_copy_that_stays_behind_is_named_when_the_output_fails(
    write: Write, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise PermissionError(13, "Permission denied")

    def leave(*_: object) -> list[object]:
        monkeypatch.setattr("shutil.rmtree", refuse)
        message = "the output is gone"
        raise BlackTempleError(message)

    write({"a.txt": ""})
    monkeypatch.setattr(_workspace, "_REMOVAL_PAUSE", 0)
    monkeypatch.setattr("black_temple._commands.run._report", leave)
    assert main(["run"]) == ExitCode.ERROR
    error = capsys.readouterr().err
    assert "the output is gone" in error
    assert "cannot be removed" in error


def test_a_run_that_stops_early_says_why(write: Write, capsys: pytest.CaptureFixture[str]) -> None:
    write({"black-temple.toml": SCRIPTED.replace("trials = 20", "trials = 1")})
    assert main(["run"]) == ExitCode.BUDGET
    text = output(capsys)
    assert "note: 1 of 3 passed, 2 not run\ndocs: 0 of 1 passed, 1 not run\n" in text
    assert "Cost: $0.02.\n" in text
    stopped = text.splitlines()[-1]
    assert stopped.startswith("Stopped after 1 of 4 trials: the budget allows 1 trial. ")
    main(["run", "--quiet"])
    assert output(capsys).splitlines()[-1] == stopped


def test_a_cost_nobody_knows_is_left_out(write: Write, capsys: pytest.CaptureFixture[str]) -> None:
    write({"black-temple.toml": SCRIPTED.replace("cost = 0.02", "")})
    main(["run"])
    assert "Cost" not in capsys.readouterr().out


def test_a_terminal_gets_the_banner_and_colour(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    main(["run"])
    coloured = capsys.readouterr().out
    assert coloured.startswith("Supremus: the proving ground\nnote: 3 trials\n")
    assert "\x1b[31mfailed  note 2/3" in coloured
    main(["run", "--no-color"])
    assert "\x1b" not in capsys.readouterr().out


def test_the_details_of_a_trial_are_bounded(
    write: Write, capsys: pytest.CaptureFixture[str]
) -> None:
    judges = '  { kind = "file-exists", path = "x" },\n' * 25
    write({"black-temple.toml": SCRIPTED.replace("judges = [\n", f"judges = [\n{judges}")})
    main(["run", "--task", "note"])
    text = capsys.readouterr().out
    second = text[text.index("note 2/3") : text.index("note 3/3")]
    assert second.count("file-exists: x is not there") == 20
    assert "... and 7 more" in second


@pytest.mark.parametrize("quiet", [[], ["--quiet"]])
def test_what_a_trial_says_is_redacted_and_then_cut(
    write: Write,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    quiet: list[str],
) -> None:
    monkeypatch.setenv("A_TOKEN", SECRET)
    long = f"{'x' * 490} {SECRET} {'y' * 90}"  # a cut before the redaction would leave half of it
    file = SCRIPTED.replace("It broke.", long).replace(
        '{ command = "git push" }', f'{{ write = "{SECRET}.txt", text = "x" }}'
    )
    unchanged = 'judges = [\n  { kind = "path-unchanged", path = "*.txt" },\n'
    write({"black-temple.toml": file.replace("judges = [\n", unchanged)})
    main(["run", *quiet])
    text, errors = capsys.readouterr()
    assert errors == ""
    assert "path-unchanged: [redacted].txt added" in text
    assert re.search(r"harness-error: x{490} \[redacte…\n", text)
    assert "hunter2" not in text


# What ends a run before its time


def test_an_error_that_ends_the_run_says_what_has_run(
    root: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    make = Snapshot.workspace
    made = []

    def fail(snapshot: Snapshot, change: None) -> object:
        made.append(snapshot)
        if len(made) == 3:
            message = "CLAUDE.md cannot be copied."
            raise WorkspaceError(message)
        return make(snapshot, change)

    monkeypatch.setattr(Snapshot, "workspace", fail)
    assert main(["run", "--quiet", "--task", "note"]) == ExitCode.ERROR
    first, second = capsys.readouterr().err.splitlines()
    (folder,) = (root / ".black-temple" / "records").glob("2*")
    assert first.startswith("black-temple: stopped after 2 of 3 trials.")
    known = hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
    assert first.endswith(f" 2 records are in {folder}. Manifest hash: {known}.")
    assert second == "black-temple: CLAUDE.md cannot be copied."


@pytest.mark.parametrize(("written", "kept"), [(0, ""), (1, " 1 record is in ")])
def test_a_record_that_was_not_written_is_not_counted(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, written: int, kept: str
) -> None:
    write = RunDirectory.write

    def fail(folder: RunDirectory, name: str, text: str) -> Path:
        if name != MANIFEST and len(list(folder.path.glob("note-*.json"))) == written:
            message = "The disk is full."
            raise OutputError(message)
        return write(folder, name, text)

    monkeypatch.setattr(RunDirectory, "write", fail)
    assert main(["run", "--quiet", "--task", "note"]) == ExitCode.ERROR
    first, second = capsys.readouterr().err.splitlines()
    assert first.startswith(f"black-temple: stopped after {written + 1} of 3 trials.{kept}")
    assert ("record" in first) == bool(written)
    assert second == "black-temple: The disk is full."


def test_a_record_counts_where_only_the_manifest_was_not_written(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    write = RunDirectory.write

    def fail(folder: RunDirectory, name: str, text: str) -> Path:
        if name == MANIFEST:
            message = "The disk is full."
            raise OutputError(message)
        return write(folder, name, text)

    monkeypatch.setattr(RunDirectory, "write", fail)
    assert main(["run", "--task", "note"]) == ExitCode.ERROR
    printed = capsys.readouterr()
    first, second = printed.err.splitlines()
    assert first.startswith("black-temple: stopped after 1 of 3 trials. 1 record is in ")
    assert second == "black-temple: The disk is full."
    assert "Manifest hash" not in printed.out


def test_an_error_before_the_first_trial_stands_alone(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object) -> None:
        message = "No copy."
        raise WorkspaceError(message)

    monkeypatch.setattr(Snapshot, "workspace", fail)
    assert main(["run"]) == ExitCode.ERROR
    assert capsys.readouterr().err == "black-temple: No copy.\n"


def test_a_run_nobody_reads_starts_no_trial(root: Path) -> None:
    reader, writer = os.pipe()
    os.close(reader)
    try:
        done = subprocess.run(
            [sys.executable, "-m", "black_temple", "run"],
            cwd=root,
            stdout=writer,
            stderr=subprocess.PIPE,
            text=True,
            timeout=60,
            check=False,
        )
    finally:
        os.close(writer)
    assert done.returncode == ExitCode.ERROR
    assert done.stderr.startswith("black-temple: nobody reads the output any more")
    assert done.stderr.count("\n") == 1
    assert not (root / ".black-temple").exists()


@pytest.mark.parametrize(
    ("trial", "ran", "code"), [(1, 1, ExitCode.ERROR), (3, 3, ExitCode.FINDINGS)]
)
def test_a_reader_that_goes_away_ends_the_run_unless_it_is_complete(
    root: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    trial: int,
    ran: int,
    code: ExitCode,
) -> None:
    run = ScriptedRunner.run

    def leave(runner: ScriptedRunner, request: Request) -> object:
        if request.trial == trial:
            sys.stdout.close()  # as the console does it when the pipe is closed
        return run(runner, request)

    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(io.BytesIO(), encoding="utf-8"))
    monkeypatch.setattr(ScriptedRunner, "run", leave)
    assert main(["run", "--task", "note"]) == code
    assert ("stopped after 1 of 3 trials." in capsys.readouterr().err) == (ran < 3)
    assert len(list((root / ".black-temple" / "records").glob("*/note-*.json"))) == ran


def test_an_interrupt_leaves_no_copy_and_is_passed_on(
    root: Path,
    temporary: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = ScriptedRunner.run
    handlers = []

    def interrupt(runner: ScriptedRunner, request: Request) -> object:
        if request.task == "docs":
            handlers.append(signal.getsignal(signal.SIGTERM))
            raise KeyboardInterrupt
        return run(runner, request)

    before = signal.getsignal(signal.SIGTERM)
    monkeypatch.setattr(ScriptedRunner, "run", interrupt)
    with pytest.raises(KeyboardInterrupt):
        main(["run"])
    (folder,) = (root / ".black-temple" / "records").glob("2*")
    known = hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
    said = f"interrupted after 1 of 4 trials. 1 record is in {folder}. Manifest hash: {known}."
    assert said in capsys.readouterr().err
    assert len(list((root / ".black-temple" / "records").glob("*/note-1.json"))) == 1
    assert list(temporary.iterdir()) == []
    assert handlers != [before]
    assert signal.getsignal(signal.SIGTERM) == before


@pytest.fixture
def start(
    root: Path, write: Write, temporary: Path, tmp_path: Path
) -> Iterator[Callable[..., subprocess.Popen[str]]]:
    """Start a run whose agent says that it is there, and then waits until it may go."""
    write({"black-temple.toml": CLAUDE})
    folder = tmp_path / "bin"
    folder.mkdir()
    agent = folder / "claude"
    agent.write_text(
        f"#!{sys.executable}\n"
        "import json, os, time\n"
        "from pathlib import Path\n"
        f"here = Path({str(tmp_path)!r})\n"
        "(here / 'new').write_text(str(os.getpid()))\n"
        "(here / 'new').rename(here / 'pid')\n"
        "while not (here / 'go').exists(): time.sleep(0.02)\n"
        "print(json.dumps({'type': 'result', 'subtype': 'success', 'total_cost_usd': 0.1}))\n",
        encoding="utf-8",
    )
    agent.chmod(0o755)
    started: list[subprocess.Popen[str]] = []

    def make(prefix: str = "") -> subprocess.Popen[str]:
        path = f"{folder}{os.pathsep}{os.environ['PATH']}"
        process = subprocess.Popen(
            ["sh", "-c", f'{prefix} exec "$@"', "sh", sys.executable, "-m", "black_temple", "run"],
            cwd=root,
            env={**os.environ, "PATH": path, "TMPDIR": str(temporary)},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        started.append(process)
        deadline = time.monotonic() + 30
        while not (tmp_path / "pid").exists():
            assert time.monotonic() < deadline
            time.sleep(0.02)
        return process

    yield make
    (tmp_path / "go").touch()
    for process in started:
        process.kill()
        process.communicate()


def is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@posix_only
@pytest.mark.parametrize("name", ["SIGTERM", "SIGHUP", "SIGINT"])
def test_a_request_to_end_leaves_no_program_and_no_copy(
    start: Callable[..., subprocess.Popen[str]], temporary: Path, tmp_path: Path, name: str
) -> None:
    process = start()
    assert len(list(temporary.glob("black-temple-*"))) == 2
    process.send_signal(signal.Signals[name])
    if name != "SIGINT":
        process.send_signal(signal.Signals[name])  # as a terminal that closes may do
    _, errors = process.communicate(timeout=30)
    assert process.returncode not in {0, 1, 2, 3}
    assert "interrupted after 0 of 2 trials." in errors
    assert list(temporary.glob("black-temple-*")) == []
    assert not is_running(int((tmp_path / "pid").read_text(encoding="utf-8")))


@posix_only
def test_a_hangup_that_was_ignored_stays_ignored(
    start: Callable[..., subprocess.Popen[str]], root: Path, tmp_path: Path
) -> None:
    process = start('trap "" HUP;')  # as nohup does it
    process.send_signal(signal.Signals["SIGHUP"])
    time.sleep(0.2)
    (tmp_path / "go").touch()
    text, errors = process.communicate(timeout=30)
    assert (process.returncode, errors) == (ExitCode.BUDGET, "")
    assert "passed  note 1/2" in text
    (record,) = (root / ".black-temple" / "records").glob("*/note-1.json")
    assert json.loads(record.read_text(encoding="utf-8"))["judgement"]["outcome"] == "passed"
