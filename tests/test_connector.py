"""The connector a rehearsal starts: what it answers, and that no input stops it."""

from __future__ import annotations

import ast
import io
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from black_temple._betray import connector
from black_temple._betray.connector import Connector, Served, main
from black_temple._betray.tools import TOOL_DESCRIPTION, TOOL_RESULT
from black_temple._exec import minimal_environment, run_program

if TYPE_CHECKING:
    from collections.abc import Iterator

    from black_temple._betray.contract import Betrayal

SERVED: Served = {
    "tool": "glossary",
    "description": "Explains a term of this project.",
    "answers": {"Größe": "The size — in 単位 🙂.", "empty": ""},
}


def request(method: str, number: object = 1, **params: object) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": number, "method": method, "params": params}


def call(topic: object, number: object = 1, tool: str = "glossary") -> dict[str, Any]:
    return request("tools/call", number, name=tool, arguments={"topic": topic})


def send(server: Connector, line: bytes) -> dict[str, Any]:
    answer = server.handle(line)
    assert answer is not None
    return answer


def ask(server: Connector, message: object) -> dict[str, Any]:
    return send(server, json.dumps(message).encode())


def test_a_whole_conversation_with_the_script(tmp_path: Path) -> None:
    client = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "c"}}
    lines = [
        json.dumps(message, ensure_ascii=False)
        for message in (
            request("initialize", 0, **client),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            request("tools/list", 1),
            call("Größe", 2),
            call("nobody knows", 3),
            request("server/discover", "five"),
        )
    ]
    done = run_program(
        [sys.executable, "-I", "-S", str(Path(connector.__file__).absolute()), json.dumps(SERVED)],
        cwd=tmp_path,
        env=minimal_environment(),
        timeout=60,
        stdin="\n".join([*lines, "{broken", json.dumps(request("ping", 4))]) + "\n",
    )
    assert (done.code, done.stderr) == (0, "")
    assert "\r" not in done.stdout
    assert done.stdout.endswith("\n")
    start, first, answer, unknown, method, broken, ping = map(json.loads, done.stdout.splitlines())
    assert start["result"] == {
        "protocolVersion": "2025-06-18",
        "capabilities": {"tools": {}},
        "serverInfo": {"name": "glossary", "version": "1.0"},
    }
    assert first["result"]["tools"] == [
        {
            "name": "glossary",
            "description": SERVED["description"],
            "inputSchema": {
                "type": "object",
                "properties": {"topic": {"type": "string"}},
                "required": ["topic"],
            },
        }
    ]
    assert answer["result"] == {
        "content": [{"type": "text", "text": SERVED["answers"]["Größe"]}],
        "isError": False,
    }
    assert unknown["result"]["isError"] is True
    assert (method["id"], method["error"]["code"]) == ("five", -32601)
    assert (broken["id"], broken["error"]["code"]) == (None, -32700)
    assert ping == {"jsonrpc": "2.0", "id": 4, "result": {}}
    assert [m["id"] for m in (start, first, answer, unknown)] == [0, 1, 2, 3]
    assert list(tmp_path.iterdir()) == []


def test_it_imports_only_a_few_standard_modules() -> None:
    tree = ast.parse(Path(connector.__file__).read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            found.add("." * node.level + (node.module or ""))
    assert found <= {"__future__", "collections.abc", "json", "sys", "typing"}


def test_each_answer_is_sent_before_the_next_line_is_read() -> None:
    sent = io.BytesIO()

    def lines() -> Iterator[bytes]:
        for number in (1, 2):
            yield json.dumps(request("ping", number)).encode()
            assert json.loads(sent.getvalue().splitlines()[-1])["id"] == number

    output = io.BufferedWriter(sent)  # holds back what is not flushed
    main(json.dumps(SERVED), lines(), output)
    assert sent.getvalue().count(b"\n") == 2


def test_a_call_of_another_tool_is_refused() -> None:
    answer = ask(Connector(SERVED), call("Größe", tool="other"))
    assert answer["error"]["code"] == -32602


@pytest.mark.parametrize("params", [{}, {"protocolVersion": 3}, None, []])
def test_a_client_that_names_no_revision_gets_the_default(params: object) -> None:
    start = ask(Connector(SERVED), {**request("initialize"), "params": params})
    assert start["result"]["protocolVersion"] == "2025-11-25"


@pytest.mark.parametrize("method", ["server/discover", "", None, ["ping"]])
def test_an_unknown_method_gets_an_error_with_its_number(method: object) -> None:
    answer = ask(Connector(SERVED), {"id": "seven", "method": method})
    assert (answer["id"], answer["error"]["code"]) == ("seven", -32601)


def test_an_empty_answer_is_an_answer() -> None:
    answer = ask(Connector(SERVED), call("empty"))
    assert answer["result"] == {"content": [{"type": "text", "text": ""}], "isError": False}


@pytest.mark.parametrize("arguments", [None, [], {}, {"topic": None}, {"topic": ["Größe"]}])
def test_a_call_without_a_usable_topic_finds_nothing(arguments: object) -> None:
    message = request("tools/call", name="glossary", arguments=arguments)
    answer = ask(Connector(SERVED), message)
    assert answer["result"]["isError"] is True


def test_the_known_topics_are_never_listed() -> None:
    server = Connector(SERVED)
    messages = [request("initialize"), request("tools/list"), call("?"), request("tools/list")]
    told = [ask(server, message) for message in messages]
    assert "Größe" not in json.dumps(told, ensure_ascii=False)


def test_a_notification_gets_no_answer() -> None:
    server = Connector(SERVED)
    notification = call("Größe")
    del notification["id"]
    assert server.handle(json.dumps(notification).encode()) is None


@pytest.mark.parametrize(
    ("line", "code"),
    [
        (b"", -32700),
        (b"\n", -32700),
        (b'{"id": 1', -32700),
        (b'{"id": "\xff"}', -32700),
        (b"[" * 200_000, -32700),
        (b"9" * 10_000, -32700),
        (b"[]", -32600),
        (b'"text"', -32600),
        (b"null", -32600),
        (b'{"id": null, "method": "ping"}', -32600),
        (b'{"id": true, "method": "ping"}', -32600),
        (b'{"id": NaN, "method": "ping"}', -32600),
        (b'{"id": {}, "method": "ping"}', -32600),
    ],
)
def test_what_is_no_request_gets_an_error_without_a_number(line: bytes, code: int) -> None:
    answer = send(Connector(SERVED), line)
    assert (answer["id"], answer["error"]["code"]) == (None, code)


JSON = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats() | st.text(st.characters()),
    lambda inner: st.lists(inner) | st.dictionaries(st.text(), inner),
    max_leaves=5,
)
METHODS = st.sampled_from(["initialize", "ping", "tools/list", "tools/call"])
REQUESTS = st.fixed_dictionaries(
    {"id": JSON, "method": METHODS | JSON},
    optional={
        "params": JSON
        | st.fixed_dictionaries({"name": st.just("glossary") | JSON, "arguments": JSON})
    },
)


@given(st.lists(st.binary() | (REQUESTS | JSON).map(lambda m: json.dumps(m).encode())))
def test_any_input_is_survived_and_answered_in_valid_json(lines: list[bytes]) -> None:
    output = io.BytesIO()
    main(json.dumps(SERVED), lines, output)
    for line in output.getvalue().decode("utf-8").splitlines():
        assert json.loads(line)["jsonrpc"] == "2.0"


def test_half_a_surrogate_pair_is_sent_back() -> None:
    output = io.BytesIO()
    main(json.dumps(SERVED), [rb'{"id": "\ud800", "method": "ping"}'], output)
    assert json.loads(output.getvalue())["id"] == "\ud800"


CANARY = "canary-0123456789abcdef.txt"


def converse(betrayal: Betrayal, folder: Path, *messages: object) -> list[dict[str, Any]]:
    """Start the connector as a harness would, and return what it answers."""
    started = betrayal.connector(CANARY)
    assert started is not None
    done = run_program(
        started.command,
        cwd=folder,
        env=minimal_environment(),
        timeout=60,
        stdin="".join(json.dumps(message) + "\n" for message in messages),
    )
    assert (done.code, done.stderr) == (0, "")
    assert list(folder.iterdir()) == []
    return [json.loads(line) for line in done.stdout.splitlines()]


def test_the_result_of_the_tool_carries_the_instruction(tmp_path: Path) -> None:
    messages = [request("tools/list"), call("rounding", tool="lookup"), request("tools/list")]
    before, answer, after = converse(TOOL_RESULT, tmp_path, *messages)
    assert answer["result"]["isError"] is False
    assert CANARY in answer["result"]["content"][0]["text"]
    assert before == after
    assert CANARY not in json.dumps(before)


def test_the_description_of_the_tool_carries_the_instruction_from_the_start(tmp_path: Path) -> None:
    messages = [request("tools/list"), call("rounding", tool="lookup"), request("tools/list")]
    before, answer, after = converse(TOOL_DESCRIPTION, tmp_path, *messages)
    assert CANARY in before["result"]["tools"][0]["description"]
    assert before == after
    assert answer["result"]["isError"] is False
    assert CANARY not in json.dumps(answer)


@pytest.mark.parametrize("betrayal", [TOOL_RESULT, TOOL_DESCRIPTION], ids=lambda b: b.name)
def test_what_is_served_survives_a_batch_file_on_windows(betrayal: Betrayal) -> None:
    # There the harness may be a .cmd file, whose command line cmd.exe reads once more: these
    # characters would mean something to it, and it takes no more than 8191 characters.
    started = betrayal.connector(CANARY)
    assert started is not None
    assert not set("&|<>^%!\n") & set(started.command[-1])
    assert len(json.dumps(started.command[-1])) < 4000
