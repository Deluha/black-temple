"""The scripts the settings start: which words of a command count, and what an error may say."""

from __future__ import annotations

import json
import time

import pytest

from black_temple import _errors
from black_temple._setup.hooks import StartedScript, started_scripts

SECRET = "sk-hunter2"  # noqa: S105  # planted, to prove that no message repeats it


def scripts(command: str, **extra: object) -> list[str]:
    hook = {"type": "command", "command": command, **extra}
    settings = {"hooks": {"Stop": [{"hooks": [hook]}]}}
    return [script.path for script in started_scripts(json.dumps(settings))]


def test_hooks_and_the_status_line_are_read_with_key_and_line() -> None:
    text = """{
  "statusLine": {"type": "command", "command": "bash tools/status.sh"},
  "hooks": {
    "PreToolUse": [{"matcher": "Bash", "hooks": [
      {"type": "command", "command": "\\"$CLAUDE_PROJECT_DIR\\"/.claude/hooks/a.py"},
      {"type": "command", "command": "python3", "args": ["$CLAUDE_PROJECT_DIR/b c.py"]}
    ]}],
    "Stop": [{"hooks": [{"type": "command", "command": "node hooks/\\u0061b.js"}]}]
  }
}"""
    assert started_scripts(text) == [
        StartedScript("hooks.PreToolUse", ".claude/hooks/a.py", 5, guarded=False),
        # Escaped in the text, so not found there.
        StartedScript("hooks.Stop", "hooks/ab.js", 1, guarded=False),
        StartedScript("statusLine", "tools/status.sh", 2, guarded=False),
    ]


@pytest.mark.parametrize(
    ("command", "paths"),
    [
        ("$CLAUDE_PROJECT_DIR/a.sh", ["a.sh"]),
        ('"${CLAUDE_PROJECT_DIR}/x/a.sh" --flag', ["x/a.sh"]),
        ('python3 -u "$CLAUDE_PROJECT_DIR"/x/a.py b/c.py', ["x/a.py"]),
        ("./x/a.sh", ["x/a.sh"]),
        ("x/tool", ["x/tool"]),
        ("uv run python x/a.py", ["x/a.py"]),
        ("uv run x/a.py", ["x/a.py"]),
        ("/usr/bin/env A=1 bash x/a.sh", ["x/a.sh"]),
        ("A=1 B=2 x/a.sh", ["x/a.sh"]),
        ("true && x/a.sh || x/b.sh; . x/c.sh | tee x/d.sh", ["x/a.sh", "x/b.sh", "x/c.sh"]),
        ("true\nx/a.sh", ["x/a.sh"]),
        ("bash \\\n x/a.sh", ["x/a.sh"]),
        ("if true; then x/a.sh; fi", ["x/a.sh"]),
        ("(x/a.sh)", ["x/a.sh"]),
        ("cat < x/in.sh > x/out.sh 2>&1", []),
        ("x/a.sh>x/out", ["x/a.sh"]),
        ('cd "$CLAUDE_PROJECT_DIR" && ./x/a.sh && $CLAUDE_PROJECT_DIR/b.sh', ["b.sh"]),
    ],
)
def test_a_started_script_is_found(command: str, paths: list[str]) -> None:
    assert scripts(command) == paths


@pytest.mark.parametrize(
    "command",
    [
        "a.sh",  # looked up in PATH
        "bash a.sh",
        "echo x/a.sh",
        "python -m pkg x/a.py",
        'bash -c "x/a.sh && x/b.sh"',
        "/opt/x/a.sh",
        "~/x/a.sh",
        "../x/a.sh",
        "$CLAUDE_PROJECT_DIR/../a.sh",
        "$HOME/x/a.sh",
        "$CLAUDE_PROJECT_DIR/$NAME.sh",
        "$CLAUDE_PROJECT_DIRECTORY/a.sh",
        "x/*.sh",
        "x/{a,b}.sh",
        "`which a`/x/a.sh",
        "$(dirname y)/a.sh",
        "node_modules/.bin/a",
        ".venv/bin/a",
        "bash 'x/a.sh",
        "cat <<E\nx/a.sh\nE",
        "true # x/a.sh",
        "case y in y) x/a.sh;; esac",
        "",
        "\x00",
    ],
)
def test_a_word_that_is_no_certain_script_is_passed_over(command: str) -> None:
    assert scripts(command) == []


@pytest.mark.parametrize(
    "command",
    [
        "[ -f x/a.sh ] && x/a.sh",
        '[[ -n y && -x "x/a.sh" ]] && bash x/a.sh',
        "test -e ./x/a.sh && x/a.sh",
        "if [ -r $CLAUDE_PROJECT_DIR/x/a.sh ]; then . x/a.sh; fi",
    ],
)
def test_a_script_the_command_tests_is_guarded(command: str) -> None:
    text = json.dumps({"statusLine": {"command": command}})
    assert started_scripts(text) == [StartedScript("statusLine", "x/a.sh", 1, guarded=True)]


def test_arguments_are_taken_without_a_shell() -> None:
    assert scripts("bash", args=["x/a.sh", 3]) == ["x/a.sh"]
    assert scripts("x/a.sh && x/b.sh", args=[]) == ["x/a.sh && x/b.sh"]


def test_powershell_and_an_impossibly_long_command_are_passed_over() -> None:
    extra = {"shell": "powershell"}
    assert scripts("x/a.ps1", **extra) == []
    assert scripts("x/a.sh " + "a" * 200_000) == []


@pytest.mark.parametrize(
    "settings",
    [
        None,
        [],
        {"hooks": []},
        {"hooks": {"Stop": {}}},
        {"hooks": {"Stop": [1, {"hooks": {}}, {"hooks": [1, {}, {"command": 1}]}]}},
        {"statusLine": "x/a.sh"},
    ],
)
def test_any_other_shape_counts_as_empty(settings: object) -> None:
    assert started_scripts(json.dumps(settings)) == []


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (f'{{\n"env": {{"KEY": "{SECRET}"}},\n}}', "is not valid JSON"),
        (f'{{"KEY": "{SECRET}', "is not valid JSON"),
        (f'["{SECRET}", {"9" * 5000}]', "too long"),
        (f'["{SECRET}", {"[" * 200_000}', "nested too deeply"),
    ],
    ids=["comma", "unclosed", "number", "nesting"],
)
def test_unreadable_settings_are_refused_without_their_content(text: str, message: str) -> None:
    with pytest.raises(_errors.SetupError, match=message) as caught:
        started_scripts(text)
    assert ".claude/settings.json" in str(caught.value)
    assert SECRET not in str(caught.value)
    assert caught.value.__cause__ is None
    assert caught.value.__suppress_context__


def test_the_message_for_invalid_json_names_the_line() -> None:
    with pytest.raises(_errors.SetupError, match=r"^\.claude/settings\.json:3 is not valid JSON"):
        started_scripts('{\n"a": 1\n"b": 2}')


@pytest.mark.parametrize(
    "unit", ["a", "a ", "a;", "'", "\\", "$(", "-f x/a.sh;", "x/a.sh;", "A=1 "]
)
def test_a_hostile_command_is_read_quickly(unit: str) -> None:
    command = unit * (130_000 // len(unit))
    start = time.perf_counter()
    scripts(command)
    assert time.perf_counter() - start < 10
