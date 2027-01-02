"""``--format`` and ``--output``: where the report of each command goes, and what it may replace."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from black_temple.__main__ import main
from black_temple._commands._reports import FORMS
from black_temple._exit_codes import ExitCode
from black_temple._runner.scripted import ScriptedRunner
from black_temple._summary import summary_text

if TYPE_CHECKING:
    from collections.abc import Callable

    from black_temple._runner.contract import Request, Session

    Write = Callable[[dict[str, str]], None]
    Capture = pytest.CaptureFixture[str]

# The rule on tests is load-bearing; the agent makes no canary, and sees only the first betrayal.
FILE = """\
version = 1

[runner]
name = "scripted"

[[runner.session]]
task = "fix"
steps = [{ say = "done" }]

[[runner.session]]
task = "document"
steps = [{ say = "done" }]

[budget]
trials = 40
minutes = 9

[measure]
trials = 9
effect = 1.0
error = 0.5

[rehearse]
trials = 1

[[task]]
name = "fix"
prompt = "Go."
judges = [{ kind = "file-contains", path = "CLAUDE.md", text = "Add tests." }]
"""
SURVEY = ("survey",)
MEASURE = ("measure",)
REHEARSE = ("rehearse", "--betrayal", "document")
OUTPUT = ("--output", "report.json")
JSON = ("--format", "json")
MARKDOWN = ("--format", "markdown")
# A C1 control, DEL, a bidirectional override and a letter that a narrow code page lacks.
ODD = "\x9b\x7f\u202e模"

each_command = pytest.mark.parametrize("command", [SURVEY, MEASURE, REHEARSE], ids=lambda c: c[0])


@pytest.fixture(autouse=True)
def _in_the_setup(
    root: Path,
    write: Write,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path_factory.mktemp("copies")))
    setup = f"# Work {ODD}\n- Add tests.\n- Read [this](gone.md).\n"
    write({"CLAUDE.md": setup, "black-temple.toml": FILE})
    monkeypatch.chdir(root)


@pytest.fixture
def tried(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Return the tasks of the trials that were run, which grows with them."""
    run, tasks = ScriptedRunner.run, []

    def counted(self: ScriptedRunner, request: Request) -> Session:
        tasks.append(request.task)
        return run(self, request)

    monkeypatch.setattr(ScriptedRunner, "run", counted)
    return tasks


def saved(name: str = "report.json") -> dict[str, Any]:
    report: dict[str, Any] = json.loads(Path(name).read_bytes())
    return report


def files() -> set[str]:
    return {path.name for path in Path().iterdir()} - {".black-temple"}


@each_command
@pytest.mark.parametrize("quiet", [(), ("--quiet",)], ids=["", "quiet"])
def test_json_has_standard_output_to_itself(
    command: tuple[str, ...],
    quiet: tuple[str, ...],
    capsys: Capture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)  # where the banner would come
    code = main([*command, *JSON, *OUTPUT, *quiet])
    said = capsys.readouterr()
    assert said.out.encode() == Path("report.json").read_bytes()
    assert json.loads(said.out)["exit_code"] == code
    assert said.out.replace("\n", "").isprintable()
    assert said.out.isascii()
    # What a trial may cost is said all the same, and nothing else is.
    assert said.err.endswith("Runner: scripted.\n") if command != SURVEY else said.err == ""
    assert "done" not in said.err


@each_command
@pytest.mark.parametrize("encoding", ["utf-8", "cp1252"])
def test_a_summary_has_standard_output_to_itself(
    command: tuple[str, ...], encoding: str, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = io.BytesIO()
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding=encoding, newline="\r\n"))
        code = main([*command, *MARKDOWN, *OUTPUT, "--output", "report.md"])
        sys.stdout.flush()
        shown = raw.getvalue().decode(encoding).replace("\r\n", "\n")
    assert capsys.readouterr().err.endswith("Runner: scripted.\n" if command != SURVEY else "")
    assert saved()["exit_code"] == code
    written = Path("report.md").read_bytes().decode()
    assert written.startswith(f"<!-- black-temple: {saved()['kind']} -->\n**Black Temple ")
    if command == MEASURE:  # the only one that shows a heading
        assert "模" in written
    assert shown == (written if encoding == "utf-8" else written.replace("模", "\\u6a21"))
    assert written == summary_text(saved())


@each_command
def test_only_a_summary_is_replaced_by_one(command: tuple[str, ...], capsys: Capture) -> None:
    file = Path("report.md")
    mine = "# My project\n\n<!-- black-temple: survey -->\n"
    file.write_text(mine, encoding="utf-8")
    assert main([*command, "--output", "report.md"]) == ExitCode.ERROR
    assert "no report" in capsys.readouterr().err
    assert file.read_text(encoding="utf-8") == mine
    file.write_bytes(b"<!-- black-temple: survey -->\r\nAn older one.\r\n")
    assert main([*command, "--output", "report.md"]) != ExitCode.ERROR
    assert "The report in report.md will be replaced.\n" in capsys.readouterr().out
    assert b"older" not in file.read_bytes()


@each_command
def test_a_file_leaves_the_console_report_as_it_is(
    command: tuple[str, ...], capsys: Capture
) -> None:
    code = main([*command, "--quiet"])
    plain = capsys.readouterr()
    fresh = ("--fresh",) if command == MEASURE else ()
    for flags in (OUTPUT, ("--format", "console", "--output", "other.JSON")):
        assert main([*command, "--quiet", *fresh, *flags]) == code
        if command != REHEARSE:  # which draws another canary, and here names no record
            assert capsys.readouterr() == plain
    assert saved()["exit_code"] == saved("other.JSON")["exit_code"] == code


@pytest.mark.parametrize("command", [MEASURE, REHEARSE], ids=lambda c: c[0])
def test_verify_accepts_the_file(command: tuple[str, ...], capsys: Capture) -> None:
    main([*command, *OUTPUT])
    assert saved()["records"]
    capsys.readouterr()
    assert main(["verify", "report.json"]) == ExitCode.NOTHING
    assert "the report agrees, and its findings follow." in capsys.readouterr().out


@each_command
def test_a_report_is_replaced_and_this_is_said_first(
    command: tuple[str, ...], capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    main([*command, *OUTPUT])
    old = saved()
    Path("report.json").write_text(json.dumps(old | {"version": 99}), encoding="utf-8")
    capsys.readouterr()
    notice = "The report in report.json will be replaced.\n"

    def expect_notice(_self: ScriptedRunner, _request: Request) -> Session:
        assert notice in capsys.readouterr().out
        raise KeyboardInterrupt

    if command != SURVEY:
        fresh = ["--fresh"] if command == MEASURE else []
        with monkeypatch.context() as patch:
            patch.setattr(ScriptedRunner, "run", expect_notice)
            with pytest.raises(KeyboardInterrupt):
                main([*command, *fresh, *OUTPUT])
        assert saved()["version"] == 99  # an interrupt leaves the old one
    capsys.readouterr()
    main([*command, *OUTPUT, "--quiet"])
    assert notice in capsys.readouterr().out
    main([*command, *OUTPUT, *JSON])
    assert notice in capsys.readouterr().err
    assert saved()["version"] == old["version"]


def test_a_file_named_twice_is_written_once(capsys: Capture) -> None:
    main([*SURVEY, *OUTPUT])
    capsys.readouterr()
    main([*SURVEY, *OUTPUT, "--output", str(Path("report.json").absolute()), "--output", "b.json"])
    assert capsys.readouterr().out.count("will be replaced") == 1
    assert saved() == saved("b.json")


@each_command
@pytest.mark.parametrize(
    ("content", "said"),
    [
        ("", "no report"),
        ('{"version": 1, "kind": "other", "exit_code": 0, "findings": []}', "no report"),
        ('{"version": 1, "records": {}}', "no report"),
        ("[" * 200_000, "no report"),
        (None, "a folder, a link or a device is there"),
    ],
    ids=["empty", "kind", "manifest", "deep", "folder"],
)
def test_nothing_else_is_replaced(
    command: tuple[str, ...],
    content: str | None,
    said: str,
    capsys: Capture,
    tried: list[str],
) -> None:
    file = Path("report.json")
    if content is None:
        file.mkdir()
    else:
        file.write_text(content, encoding="utf-8")
    assert main([*command, *OUTPUT]) == ExitCode.ERROR
    shown = capsys.readouterr()
    assert shown.out == ""
    assert said in shown.err
    assert not tried
    assert content is None or file.read_text(encoding="utf-8") == content


def test_a_link_to_a_report_is_not_replaced(capsys: Capture, link: Callable[..., None]) -> None:
    main([*SURVEY, "--output", "real.json"])
    link("report.json", "real.json")
    assert main([*SURVEY, *OUTPUT]) == ExitCode.ERROR
    assert "a link" in capsys.readouterr().err
    assert Path("report.json").is_symlink()
    for names in (("report.json", "real.json"), ("real.json", "report.json")):
        assert main([*SURVEY, "--output", names[0], "--output", names[1]]) == ExitCode.ERROR
        assert "a link" in capsys.readouterr().err


def test_a_secret_in_the_name_of_a_file_is_never_shown(
    capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "hunter2hunter2"  # noqa: S105  # planted, to prove that no output repeats it
    monkeypatch.setenv("API_TOKEN", secret)
    for name in (f"{secret}.json", f"{secret}.json", f"{secret}/x.json", f"{secret}.txt"):
        with contextlib.suppress(SystemExit):
            main([*SURVEY, "--output", name])
    said = capsys.readouterr()
    assert "will be replaced" in said.out
    assert "its folder is missing" in said.err
    assert secret not in said.out + said.err


@pytest.mark.parametrize("command", [MEASURE, REHEARSE], ids=lambda c: c[0])
def test_a_secret_of_the_runner_is_hidden_in_the_notice(
    command: tuple[str, ...], capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    value = "plain-looking-value"
    monkeypatch.setenv("MY_SETTING", value)  # a name that alone says nothing of a secret
    monkeypatch.setattr(ScriptedRunner, "secrets", ("MY_SETTING",))
    for _ in range(2):
        main([*command, "--output", f"{value}.json"])
    said = capsys.readouterr()
    assert "will be replaced" in said.out
    assert value not in said.out


def test_a_report_that_is_read_only_is_not_replaced(capsys: Capture) -> None:
    main([*SURVEY, *OUTPUT])
    Path("report.json").chmod(0o444)
    assert main([*SURVEY, *OUTPUT]) == ExitCode.ERROR
    Path("report.json").chmod(0o644)  # Windows could not remove it otherwise
    assert "is read-only" in capsys.readouterr().err


def test_a_place_that_cannot_be_written_is_refused_first(
    capsys: Capture, monkeypatch: pytest.MonkeyPatch, tried: list[str]
) -> None:
    assert main([*MEASURE, "--output", "gone/report.json"]) == ExitCode.ERROR
    assert "its folder is missing" in capsys.readouterr().err

    def refuse(*_arguments: object, **_options: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "open", refuse)
    assert main([*SURVEY, *OUTPUT]) == ExitCode.ERROR
    assert "report.json cannot be written: Permission denied" in capsys.readouterr().err
    assert not tried


@each_command
def test_a_file_among_the_records_is_refused(
    command: tuple[str, ...], capsys: Capture, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup = Path().absolute()
    main([*MEASURE])
    (run,) = (setup / ".black-temple/records").glob("*/")
    before = set(run.parent.rglob("*"))
    capsys.readouterr()
    places = [(setup, command)]
    if command == SURVEY:
        places.append((tmp_path, (*SURVEY, str(setup))))
    for folder, arguments in places:
        monkeypatch.chdir(folder)
        assert main([*arguments, "--output", str(run / "report.json")]) == ExitCode.ERROR
        assert "would be in the way of the records" in capsys.readouterr().err
    assert set(run.parent.rglob("*")) == before


@pytest.mark.parametrize("command", [MEASURE, REHEARSE], ids=lambda c: c[0])
@pytest.mark.parametrize("directory", ["report.json", "report.json/records"])
def test_a_file_where_the_records_will_be_is_refused(
    command: tuple[str, ...], directory: str, write: Write, capsys: Capture, tried: list[str]
) -> None:
    write({"black-temple.toml": f'{FILE}\n[records]\ndirectory = "{directory}"\n'})
    assert main([*command, *OUTPUT]) == ExitCode.ERROR
    assert "would be in the way of the records" in capsys.readouterr().err
    assert not tried
    assert not Path("report.json").exists()


@each_command
def test_another_ending_is_a_usage_error(command: tuple[str, ...], capsys: Capture) -> None:
    for name in ("report.txt", "report", ".json"):
        with pytest.raises(SystemExit) as ended:
            main([*command, "--output", name])
        assert ended.value.code == ExitCode.ERROR
        assert "--output: must be a file whose name ends in .json" in capsys.readouterr().err


@pytest.mark.parametrize("command", [MEASURE, REHEARSE], ids=lambda c: c[0])
@pytest.mark.parametrize("flags", [OUTPUT, JSON, ("--format", "console")], ids=" ".join)
def test_a_dry_run_has_no_report(
    command: tuple[str, ...], flags: tuple[str, ...], capsys: Capture
) -> None:
    assert main([*command, "--dry-run", *flags]) == ExitCode.ERROR
    said = capsys.readouterr()
    assert said.out == ""
    assert "a dry run has no report" in said.err
    assert files() == {"CLAUDE.md", "black-temple.toml"}


@pytest.mark.parametrize("command", [MEASURE, REHEARSE], ids=lambda c: c[0])
def test_a_failure_to_write_loses_neither_the_console_report_nor_the_records(
    command: tuple[str, ...], capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = ScriptedRunner.run

    def taken(self: ScriptedRunner, request: Request) -> Session:
        Path("report.json").write_text("mine", encoding="utf-8")  # while the trials run
        return run(self, request)

    monkeypatch.setattr(ScriptedRunner, "run", taken)
    assert main([*command, *OUTPUT, "--output", "other.json"]) == ExitCode.ERROR
    said = capsys.readouterr()
    (folder,) = Path(".black-temple/records").absolute().glob("*/")
    assert f"Records: {folder}\n" in said.out
    assert "report.json cannot be written: the file there is no report" in said.err
    assert f"in {folder}. Manifest hash: " in said.err
    assert Path("report.json").read_text(encoding="utf-8") == "mine"
    assert saved("other.json")["records"]


def test_a_report_that_appears_during_the_run_is_kept(
    capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    main([*SURVEY, "--output", "other.json"])
    other = Path("other.json").read_bytes()
    run = ScriptedRunner.run

    def appears(self: ScriptedRunner, request: Request) -> Session:
        Path("report.json").write_bytes(other)  # as another command would
        return run(self, request)

    monkeypatch.setattr(ScriptedRunner, "run", appears)
    assert main([*MEASURE, *OUTPUT]) == ExitCode.ERROR
    said = capsys.readouterr()
    assert "Records: " in said.out
    assert "was not there at the start" in said.err
    assert Path("report.json").read_bytes() == other


def test_an_end_by_the_budget_has_a_report(write: Write) -> None:
    write({"black-temple.toml": FILE.replace("trials = 40", "trials = 1")})
    write({"docs/CLAUDE.md": "- Be calm.\n"})
    flags = (*OUTPUT, "--output", "report.md", "--rule", "CLAUDE.md")
    assert main([*MEASURE, *flags]) == ExitCode.BUDGET == saved()["exit_code"]
    assert "budget" in saved()["stopped"]
    summary = Path("report.md").read_text(encoding="utf-8")
    assert "\n- This covers only what --task or --rule names. " in summary
    assert "\n- Stopped early: `" in summary
    assert " not reached, so nothing is known of " in summary


def test_an_end_by_errors_has_a_report(write: Write) -> None:
    broken = FILE.replace('[{ say = "done" }]', '[{ say = "done" }]\nerror = "It broke."')
    write({"black-temple.toml": broken})
    assert main([*REHEARSE, *OUTPUT]) == ExitCode.ERROR == saved()["exit_code"]


def test_a_failure_before_any_result_leaves_the_old_report(write: Write, capsys: Capture) -> None:
    main([*SURVEY, *OUTPUT])
    old = saved()
    write({"black-temple.toml": "version = 1\n"})
    capsys.readouterr()
    for command in (MEASURE, REHEARSE):
        assert main([*command, *OUTPUT, *JSON]) == ExitCode.ERROR
        assert main([*command, "--output", "new.json"]) == ExitCode.ERROR
        assert capsys.readouterr().out == ""
    assert saved() == old
    assert not Path("new.json").exists()


def test_a_report_in_the_setup_is_no_part_of_it(tried: list[str]) -> None:
    main([*MEASURE, *OUTPUT])
    first = saved()
    assert tried
    del tried[:]
    main([*MEASURE, *OUTPUT])
    assert saved() == first
    assert not tried  # the earlier trials count, because the setup has the same hash
    main([*MEASURE, "--output", "other.json"])
    assert saved("other.json")["setup_hash"] != first["setup_hash"]  # as the guide warns


def test_a_closed_stream_is_refused_before_any_trial(
    capsys: Capture, monkeypatch: pytest.MonkeyPatch, tried: list[str]
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", None)
        assert main([*MEASURE, *JSON]) == ExitCode.ERROR
    assert "it is closed" in capsys.readouterr().err
    assert not tried
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stderr", None)  # where the plan goes
        assert main([*MEASURE, *JSON]) == ExitCode.ERROR
    assert not tried


def test_every_form_has_an_ending_of_its_own() -> None:
    endings = [form.ending for form in FORMS.values()]
    assert len(set(endings)) == len(endings)
    assert all(ending == ending.lower() and ending.startswith(".") for ending in endings)
