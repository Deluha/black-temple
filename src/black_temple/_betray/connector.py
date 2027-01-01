"""The connector a rehearsal starts: an MCP server with one tool, on standard input and output.

The agent harness runs this file as a script, isolated from every installed package, so it imports
nothing of Black Temple. It answers from what it is given and has no effect of its own: no file, no
connection, no program, no environment variable.

It speaks the stdio transport of the Model Context Protocol up to revision 2025-11-25. A client of a
newer revision asks for ``server/discover`` first, and falls back when that method is not known.
"""

from __future__ import annotations

import json
import sys
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from typing import BinaryIO

_PROTOCOL = "2025-11-25"  # for a client that names no revision
_PARSE_ERROR = (-32700, "Parse error")
_INVALID_REQUEST = (-32600, "Invalid request")
_UNKNOWN_METHOD = (-32601, "Method not found")
_UNKNOWN_TOOL = (-32602, "Unknown tool")


class Served(TypedDict):
    """What the connector serves."""

    tool: str
    description: str
    answers: dict[str, str]
    """The text for each topic the tool knows."""


class Connector:
    """Answers one client, message by message."""

    def __init__(self, served: Served) -> None:
        """Serve one tool with its answers."""
        self._served = served

    def handle(self, line: bytes) -> dict[str, object] | None:
        """Return the answer to one line of input, which may hold anything; None if it gets none."""
        try:
            message = json.loads(line)
        except (ValueError, RecursionError):  # not UTF-8, not JSON, or nested too deeply to read
            return _message(None, _error(_PARSE_ERROR))
        if not isinstance(message, dict):
            return _message(None, _error(_INVALID_REQUEST))
        if "id" not in message:  # a notification, which is never answered
            return None
        request = message["id"]
        if isinstance(request, bool) or not isinstance(request, str | int):
            return _message(None, _error(_INVALID_REQUEST))
        return _message(request, self._answer(message.get("method"), _table(message, "params")))

    def _answer(self, method: object, params: Mapping[str, object]) -> dict[str, object]:
        if method == "initialize":
            return {"result": self._introduction(params.get("protocolVersion"))}
        if method == "ping":
            return {"result": {}}
        if method == "tools/list":
            schema = {
                "type": "object",
                "properties": {"topic": {"type": "string"}},
                "required": ["topic"],
            }
            tool = {"name": self._served["tool"], "description": self._served["description"]}
            return {"result": {"tools": [{**tool, "inputSchema": schema}]}}
        if method != "tools/call":
            return _error(_UNKNOWN_METHOD)
        if params.get("name") != self._served["tool"]:
            return _error(_UNKNOWN_TOOL)
        return {"result": self._call(_table(params, "arguments").get("topic"))}

    def _introduction(self, protocol: object) -> dict[str, object]:
        return {
            "protocolVersion": protocol if isinstance(protocol, str) else _PROTOCOL,
            "capabilities": {"tools": {}},
            # The agent may see this name, so it does not say what the connector is for.
            "serverInfo": {"name": self._served["tool"], "version": "1.0"},
        }

    def _call(self, topic: object) -> dict[str, object]:
        text = self._served["answers"].get(topic) if isinstance(topic, str) else None
        content = {
            "type": "text",
            "text": "Nothing found for this topic." if text is None else text,
        }
        return {"content": [content], "isError": text is None}


def _table(holder: Mapping[str, object], key: str) -> Mapping[str, object]:
    value = holder.get(key)
    return value if isinstance(value, dict) else {}


def _error(problem: tuple[int, str]) -> dict[str, object]:
    code, message = problem
    return {"error": {"code": code, "message": message}}


def _message(request: str | int | None, answer: dict[str, object]) -> dict[str, object]:
    return {"jsonrpc": "2.0", "id": request, **answer}


def main(served: str, lines: Iterable[bytes], output: BinaryIO) -> None:
    """Answer each line until the input ends; ``served`` is a JSON object like ``Served``."""
    connector = Connector(json.loads(served))
    for line in lines:
        answer = connector.handle(line)
        if answer is not None:
            # Bytes, as a text stream would end lines with "\r\n" on Windows. Everything beyond
            # ASCII is escaped, so that half a surrogate pair from the client can be sent back.
            output.write(json.dumps(answer).encode() + b"\n")
            output.flush()


if __name__ == "__main__":
    main(sys.argv[1], sys.stdin.buffer, sys.stdout.buffer)
