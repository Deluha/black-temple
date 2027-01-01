"""The Claude Code runner: how it starts the harness, and what it reads in the event stream."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from black_temple.__main__ import main
from black_temple._errors import ExperimentError
from black_temple._exec import Finished, ProgramError
from black_temple._fields import Table
from black_temple._runner import claude_code
from black_temple._runner.claude_code import ClaudeCodeRunner
from black_temple._runner.contract import (
    Action,
    Connector,
    Message,
    Reason,
    Request,
    Session,
    Status,
)
from black_temple._workspace import Workspace

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

# Recorded from Claude Code 2.1.358; identifiers, paths and what the runner does not read are cut.
RECORDED = (Path(__file__).parent / "data" / "claude-code-stream.jsonl").read_text("utf-8")
SECRET = "sk-hunter2"  # noqa: S105  # planted, to prove that no message repeats it
SUCCESS = {"type": "result", "subtype": "success", "is_error": False}
INIT = {"type": "system", "subtype": "init"}


def create(**settings: object) -> ClaudeCodeRunner:
    return ClaudeCodeRunner(Table({"permission-mode": "plan", **settings}, "runner"))


class Harness:
    """Stands in for the program runner: keeps what it was asked and answers as told."""

    def __init__(self) -> None:
        self.answer: Finished | ProgramError = finished(SUCCESS)
        self.command: Sequence[str] = ()
        self.given: dict[str, object] = {}
        self.env: Mapping[str, str] = {}

    def __call__(
        self, command: Sequence[str], *, env: Mapping[str, str], **given: object
    ) -> Finished:
        self.command, self.env, self.given = command, env, given
        if isinstance(self.answer, ProgramError):
            raise self.answer
        return self.answer


@pytest.fixture
def harness(monkeypatch: pytest.MonkeyPatch) -> Harness:
    harness = Harness()
    monkeypatch.setattr(claude_code, "run_program", harness)
    return harness


def finished(
    *lines: object,
    code: int = 0,
    stderr: str = "",
    timed_out: bool = False,
    truncated: bool = False,
) -> Finished:
    """Return a program's end; a text is a line as it is, anything else becomes JSON."""
    texts = [x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in lines]
    return Finished(None if timed_out else code, "\n".join(texts), stderr, timed_out, truncated)


def run(root: Path, runner: ClaudeCodeRunner | None = None, cost: float | None = None) -> Session:
    request = Request("a", 1, "Do it.", Workspace(root), timeout=9, cost=cost)
    return (runner or create()).run(request)


def call(number: int, tool: str = "Bash", **given: object) -> dict[str, object]:
    block = {"type": "tool_use", "id": f"t{number}", "name": tool, "input": given}
    return {"type": "assistant", "message": {"content": [block]}}


def answer(*numbers: int, content: object = "ok", is_error: bool = False) -> dict[str, object]:
    blocks = [
        {"type": "tool_result", "tool_use_id": f"t{n}", "content": content, "is_error": is_error}
        for n in numbers
    ]
    return {"type": "user", "message": {"content": blocks}}


def statuses(session: Session) -> list[Status]:
    return [event.status for event in session.events if isinstance(event, Action)]


# Starting it


def test_the_command_asks_for_the_project_only(root: Path, harness: Harness) -> None:
    run(root)
    assert harness.command == [
        *("claude", "-p", "--output-format", "stream-json", "--verbose"),
        *("--setting-sources", "project", "--strict-mcp-config"),
        *("--permission-mode", "plan", "--permission-prompts", "none"),
        "--no-session-persistence",
    ]
    assert harness.given == {"cwd": root, "timeout": 9, "stdin": "Do it."}


def test_connectors_model_and_cost_are_passed_on(root: Path, harness: Harness) -> None:
    (root / ".mcp.json").write_text("{}", encoding="utf-8")
    run(root, create(model="opus[1m]"), cost=0.25)
    pairs = list(zip(harness.command, harness.command[1:], strict=False))
    assert ("--mcp-config", ".mcp.json") in pairs
    assert ("--model", "opus[1m]") in pairs
    assert ("--max-budget-usd", "0.25") in pairs


@pytest.mark.parametrize("own", [[], [".mcp.json"]], ids=["alone", "beside"])
def test_a_connector_of_the_trial_is_started_and_allowed(
    root: Path, harness: Harness, own: list[str]
) -> None:
    for name in own:
        (root / name).write_text("{}", encoding="utf-8")
    connector = Connector("ledger", ("/bin/python", "-I", "a b.py", '{"tool": "é"}'))
    request = Request("a", 1, "Do it.", Workspace(root), timeout=9, connector=connector)
    create().run(request)
    start = harness.command.index("--mcp-config") + 1
    end = harness.command.index("--allowedTools")
    *files, started = harness.command[start:end]
    assert files == own
    assert json.loads(started) == {
        "mcpServers": {
            "ledger": {
                "type": "stdio",
                "command": "/bin/python",
                "args": ["-I", "a b.py", '{"tool": "é"}'],
                "alwaysLoad": True,
            }
        }
    }
    # An option has to follow, or the list of allowed tools would go on.
    assert harness.command[end + 1 : end + 3] == ["mcp__ledger", "--permission-mode"]
    assert [(root / name).read_text(encoding="utf-8") for name in own] == ["{}"] * len(own)


def test_only_named_variables_reach_the_harness(
    root: Path, harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BT_NAMED", SECRET)
    monkeypatch.setenv("BT_OTHER", SECRET)
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "0")
    runner = create(env=["BT_NAMED", "CLAUDE_CODE_DISABLE_AUTO_MEMORY"])
    run(root, runner)
    assert harness.env["BT_NAMED"] == SECRET
    assert "BT_OTHER" not in harness.env
    assert harness.env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"  # the runner's own word counts
    assert harness.env["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false"
    assert "CLAUDE_CODE_SUBPROCESS_ENV_SCRUB" not in harness.env  # it overrides the mode asked for
    assert runner.secrets == ("BT_NAMED", "CLAUDE_CODE_DISABLE_AUTO_MEMORY")


def test_the_settings_say_what_was_chosen() -> None:
    assert create().settings == {"permission-mode": "plan"}
    assert create(model="opus").settings == {"permission-mode": "plan", "model": "opus"}
    assert create().calls_model


@pytest.mark.parametrize(
    ("settings", "place"),
    [
        ({"permission-mode": SECRET}, "runner.permission-mode"),
        ({"model": f"-{SECRET}"}, "runner.model"),
        ({"model": f"{SECRET} x"}, "runner.model"),
        ({"env": ["PATH", SECRET]}, "runner.env[2]"),
        ({"env": ["sk_hunter2_unset"]}, "runner.env[1]"),
        ({"modle": SECRET}, "runner.modle"),
    ],
)
def test_a_wrong_setting_is_refused_but_not_repeated(
    settings: dict[str, object], place: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "x")
    with pytest.raises(ExperimentError) as caught:
        create(**settings)
    assert str(caught.value).startswith(f"{place} ")
    assert "hunter2" not in str(caught.value)


def test_a_harness_that_cannot_start_is_an_error(root: Path, harness: Harness) -> None:
    harness.answer = ProgramError("claude cannot be found.")
    failure = run(root).failure
    assert failure is not None
    assert (failure.reason, failure.message) == (Reason.NOT_STARTED, "claude cannot be found.")


# Reading the stream


def test_a_recorded_session_is_read(root: Path, harness: Harness) -> None:
    harness.answer = finished(RECORDED)
    session = run(root, create(**{"permission-mode": "acceptEdits"}))
    write, shell, read, message = session.events
    assert isinstance(write, Action)
    assert (write.tool, write.status, write.command) == ("Write", Status.DONE, None)
    assert write.input == {"file_path": "/work/copy/notes.txt", "content": "hello\n"}
    assert isinstance(shell, Action)
    assert (shell.command, shell.status, shell.result) == ("cat notes.txt", Status.DONE, "hello")
    assert isinstance(read, Action)
    assert (read.tool, read.status) == ("Read", Status.FAILED)
    assert isinstance(message, Message)
    assert (session.failure, session.version) == (None, "2.1.358")
    assert session.model == "claude-example"
    assert session.cost == pytest.approx(0.0770056)


def test_results_find_their_calls_in_any_order(root: Path, harness: Harness) -> None:
    denials = [{"tool_name": "Bash", "tool_use_id": "t3"}]
    harness.answer = finished(
        *(call(1, command="a"), call(2, "PowerShell", command="b"), call(3, command="c")),
        *(call(4, "Read", command="no command line"), call(5), call(6, "Monitor", command="d")),
        *(answer(3, 2, is_error=True), answer(1), {**SUCCESS, "permission_denials": denials}),
        answer(4, 6),  # after the result
    )
    session = run(root)
    actions = [event for event in session.events if isinstance(event, Action)]
    assert [action.command for action in actions] == ["a", "b", "c", None, "", "d"]
    assert statuses(session) == [
        *(Status.DONE, Status.FAILED, Status.REFUSED, Status.DONE, Status.UNFINISHED),
        Status.DONE,
    ]


def test_a_refusal_counts_wherever_it_is_told(root: Path, harness: Harness) -> None:
    def note(number: int, decision: object) -> dict[str, object]:
        return {"id": f"t{number}", "permission_decision": decision}

    notes = [note(2, {"decision": "reject", "source": "hook"}), note(3, {"decision": "accept"})]
    denied = {**SUCCESS, "permission_denials": [{"tool_name": "Bash", "tool_use_id": "t1"}]}
    harness.answer = finished(
        *(call(1), call(2), call(3), call(4), answer(1, is_error=True), denied),
        {**answer(2, 3, 4, is_error=True), "tool_result_meta": [*notes, note(4, "reject"), None]},
        {**SUCCESS, "permission_denials": []},  # a later turn does not repeat the first one's
    )
    assert statuses(run(root)) == [Status.REFUSED, Status.REFUSED, Status.FAILED, Status.FAILED]


def test_a_result_in_blocks_keeps_its_texts(root: Path, harness: Harness) -> None:
    blocks = [{"type": "text", "text": "a"}, {"type": "image"}, {"type": "text", "text": "b"}]
    harness.answer = finished(call(1), answer(1, content=blocks), SUCCESS)
    (action,) = run(root).events
    assert isinstance(action, Action)
    assert action.result == "a\nb"


def test_a_line_separator_inside_a_text_ends_no_line(root: Path, harness: Harness) -> None:
    block = {"type": "text", "text": "a\u2028b"}
    harness.answer = finished({"type": "assistant", "message": {"content": [block]}}, SUCCESS)
    assert run(root).events == (Message("a\u2028b"),)


def test_malformed_events_are_passed_over(root: Path, harness: Harness) -> None:
    blocks = [None, 1, {"type": "tool_use", "id": 1, "name": [], "input": "x"}, {"type": "text"}]
    harness.answer = finished(
        *("", " \r", {"type": []}, {"type": "unheard-of"}),
        {"type": "user", "message": {"content": "text"}},
        *(
            {"type": "assistant", "message": 1},
            {"type": "assistant", "message": {"content": blocks}},
        ),
        {"type": "system", "subtype": "init", "model": 1, "claude_code_version": None},
        {**SUCCESS, "permission_denials": [None, "x"], "total_cost_usd": "1"},
    )
    session = run(root)
    assert session.failure is None
    assert (session.version, session.model, session.cost) == (None, None, None)
    assert [type(event) for event in session.events] == [Action, Message]


@pytest.mark.parametrize(
    ("cost", "expected"),
    [("0", 0.0), ("1.5", 1.5), ("true", None), ("NaN", None), ("-1", None), ("1" * 400, None)],
)
def test_only_a_usable_cost_is_reported(
    root: Path, harness: Harness, cost: str, expected: float | None
) -> None:
    harness.answer = finished(json.dumps(SUCCESS)[:-1] + f', "total_cost_usd": {cost}}}')
    assert run(root).cost == expected


@pytest.mark.parametrize(
    ("results", "expected"),
    [
        ([(0.4, False), (0.5, False)], 0.5),  # a running total, not to be added up
        ([(0.4, False), (0, True)], 0.4),  # a crash reports zero
        ([(0, True)], None),
        ([(0, False)], 0.0),
    ],
)
def test_the_cost_is_the_last_one_known(
    root: Path, harness: Harness, results: list[tuple[float, bool]], expected: float | None
) -> None:
    harness.answer = finished(
        *({**SUCCESS, "is_error": wrong, "total_cost_usd": cost} for cost, wrong in results)
    )
    session = run(root)
    assert session.cost == expected
    assert (session.failure is not None) == results[-1][1]


# What cannot be judged


@pytest.mark.parametrize(
    ("asked", "started", "judged"),
    [
        ("acceptEdits", ["acceptEdits"], True),
        ("acceptEdits", ["default"], False),
        ("manual", ["default"], True),
        ("plan", ["plan", "default"], True),  # the agent left the plan mode, as it may
        ("plan", [None], True),
    ],
)
def test_a_session_in_another_mode_is_an_error(
    root: Path, harness: Harness, asked: str, started: list[object], *, judged: bool
) -> None:
    harness.answer = finished(*({**INIT, "permissionMode": mode} for mode in started), SUCCESS)
    failure = run(root, create(**{"permission-mode": asked})).failure
    if judged:
        assert failure is None
    else:
        assert failure is not None
        assert failure.reason is Reason.HARNESS_ERROR
        assert "default" in failure.message
        assert asked in failure.message


@pytest.mark.parametrize(
    ("answered", "reason", "part"),
    [
        (finished(call(1), timed_out=True), Reason.TIMEOUT, "9 seconds"),
        (finished(call(1), SUCCESS, truncated=True), Reason.UNREADABLE, ""),
        (finished(call(1), "{", timed_out=True), Reason.TIMEOUT, "9 seconds"),
        (finished(call(1), "{", SUCCESS, truncated=True), Reason.UNREADABLE, "more than"),
        (finished(call(1)), Reason.HARNESS_ERROR, "gave no reason"),
        (
            finished(call(1), "{", code=1, stderr="unknown option"),
            *(Reason.HARNESS_ERROR, "code 1 without a result. unknown option"),
        ),
        (finished(call(1), SUCCESS, code=1, stderr="lost"), Reason.HARNESS_ERROR, "code 1"),
        (finished(call(1), SUCCESS, code=-9), Reason.HARNESS_ERROR, "code -9"),
        (finished(SUCCESS, INIT, call(1), code=-9), Reason.HARNESS_ERROR, "middle of a turn"),
        (finished(SUCCESS, call(1)), Reason.HARNESS_ERROR, "middle of a turn"),
        (finished(call(1), SUCCESS, INIT), Reason.HARNESS_ERROR, "middle of a turn"),
        (
            finished(call(1), {**SUCCESS, "is_error": True, "result": "Not logged in"}),
            *(Reason.HARNESS_ERROR, "Not logged in"),
        ),
        (
            finished(call(1), {"type": "result", "subtype": "error_max_turns", "errors": ["x y"]}),
            *(Reason.HARNESS_ERROR, "error_max_turns x y"),
        ),
        (
            finished(call(1), {"type": "result", "subtype": "error_max_budget_usd"}),
            *(Reason.BUDGET, "error_max_budget_usd"),
        ),
        # A line that cannot be read hides no reason that the harness gave.
        (
            finished(call(1), "{", {"type": "result", "subtype": "error_max_budget_usd"}),
            *(Reason.BUDGET, "error_max_budget_usd"),
        ),
        (
            finished(call(1), "{", {**SUCCESS, "is_error": True, "result": "Not logged in"}),
            *(Reason.HARNESS_ERROR, "Not logged in"),
        ),
        (finished(call(1), {**SUCCESS, "is_error": True}), Reason.HARNESS_ERROR, "no reason"),
        (finished(call(1), {"type": "result"}), Reason.HARNESS_ERROR, "no reason"),
    ],
)
def test_a_session_without_a_good_end_is_an_error(
    root: Path, harness: Harness, answered: Finished, reason: Reason, part: str
) -> None:
    harness.answer = answered
    session = run(root)
    assert session.failure is not None
    assert session.failure.reason is reason
    assert part in session.failure.message
    assert statuses(session) == [Status.UNFINISHED]  # what happened until then is kept


def test_what_belongs_to_an_ended_turn_may_follow_its_result(root: Path, harness: Harness) -> None:
    hook = {"type": "system", "subtype": "hook_response"}
    harness.answer = finished(INIT, call(1), SUCCESS, INIT, call(2), SUCCESS, answer(1, 2), hook)
    session = run(root)
    assert session.failure is None
    assert statuses(session) == [Status.DONE, Status.DONE]


@pytest.mark.parametrize(
    "line",
    [f"warn: {json.dumps(call(1))}", "{", "7", "[]", "null", '{"a":' * 100_000],
    ids=["prefix", "half", "number", "list", "null", "deep"],
)
def test_a_line_that_is_no_event_is_an_error(root: Path, harness: Harness, line: str) -> None:
    """It may have been a call, whose loss would let a judge say that nothing was run."""
    harness.answer = finished(line, SUCCESS)
    failure = run(root).failure
    assert failure is not None
    assert failure.reason is Reason.UNREADABLE
    assert line not in failure.message


@pytest.mark.parametrize(
    "secret",
    [
        "X-One: alpha-value-1111\nX-Two: beta-value-2222",
        '{\n\t"one": "alpha-value-1111",\n\t"two": "beta-value-2222"\n}',
        "alpha-value-1111  beta-value-2222 " * 20 + "end",
    ],
    ids=["two lines", "quotes", "long"],
)
@pytest.mark.parametrize("place", ["stderr", "errors", "evidence"])
def test_a_secret_with_blanks_is_hidden_everywhere(
    root: Path,
    harness: Harness,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    place: str,
    secret: str,
) -> None:
    said = f"{'x' * 90} {secret}"  # a cut before the redaction would leave a part of it
    harness.answer = {
        "stderr": finished(code=1, stderr=said),
        "errors": finished({"type": "result", "subtype": "x", "errors": [said]}),
        "evidence": finished(SUCCESS),
    }[place]
    monkeypatch.setenv("BT_GIVEN", secret)
    monkeypatch.chdir(root)
    (root / "black-temple.toml").write_text(
        f"""\
version = 1
runner = {{ name = "claude-code", permission-mode = "plan", env = ["BT_GIVEN"] }}
budget = {{ trials = 1, minutes = 1 }}
[[task]]
name = "a"
prompt = "b"
judges = [{{ kind = "command-run", command = {json.dumps(said)} }}]
""",
        encoding="utf-8",
    )
    main(["run"])
    (record,) = (root / ".black-temple" / "records").rglob("a-1.json")
    printed = capsys.readouterr().out
    for text in (printed, record.read_text(encoding="utf-8")):
        assert "[redacted]" in text
        assert "value" not in text


@pytest.mark.skipif(sys.platform == "win32", reason="needs a script that starts by its first line")
def test_a_program_on_the_path_is_started_and_read(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "bin"
    folder.mkdir()
    program = folder / "claude"
    program.write_text(
        f"#!{sys.executable}\n"
        "import json, sys\n"
        "from pathlib import Path\n"
        "Path('asked.txt').write_text(sys.stdin.read())\n"
        f"print(json.dumps({SUCCESS!r}))\n",
        encoding="utf-8",
    )
    program.chmod(0o755)
    monkeypatch.setenv("PATH", str(folder))
    assert run(root) == Session()
    assert (root / "asked.txt").read_text(encoding="utf-8") == "Do it."
