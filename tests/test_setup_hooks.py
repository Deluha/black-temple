"""The scripts the settings start: which words of a command count, and what an error may say."""

from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING

import pytest

from black_temple import _errors
from black_temple._setup.hooks import StartedScript, started_scripts

if TYPE_CHECKING:
    from collections.abc import Callable

SECRET = "sk-hunter2"  # noqa: S105  # planted, to prove that no message repeats it


def started(command: str, **extra: object) -> list[StartedScript]:
    hook = {"type": "command", "command": command, **extra}
    return started_scripts(json.dumps({"hooks": {"Stop": [{"hooks": [hook]}]}}))


def scripts(command: str, **extra: object) -> list[str]:
    return [script.path for script in started(command, **extra)]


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
        StartedScript("hooks.Stop", "hooks/ab.js", 8, guarded=False),
        StartedScript("statusLine", "tools/status.sh", 2, guarded=False),
    ]


def test_every_place_of_a_repeated_command_has_its_own_line() -> None:
    text = """{
  "permissions": {"allow": ["bash x/a.sh"]},
  "statusLine": {"command": "bash x/a.sh"},
  "bash x/a.sh": "a \\" b",
  "hooks": {"Stop": [{"hooks": [
    {"command": "bash x/a.sh"},
    {"command": "ba\\u0073h x\\/a.sh"},
    {"args": [
      "x/a.sh"
    ], "command": "bash"},
    {"command" : "bash x/a.sh"}
  ]}]}
}"""
    assert [(script.key, script.path, script.line) for script in started_scripts(text)] == [
        ("hooks.Stop", "x/a.sh", 6),
        ("hooks.Stop", "x/a.sh", 7),
        ("hooks.Stop", "x/a.sh", 9),
        ("hooks.Stop", "x/a.sh", 11),
        ("statusLine", "x/a.sh", 3),
    ]


@pytest.mark.parametrize(
    ("command", "paths"),
    [
        ("$CLAUDE_PROJECT_DIR/a.sh", ["a.sh"]),
        ('"${CLAUDE_PROJECT_DIR}/x/a.sh" --flag', ["x/a.sh"]),
        ('python3 -u "$CLAUDE_PROJECT_DIR"/x/a.py b/c.py', ["x/a.py"]),
        ("./x/a.sh", ["x/a.sh"]),
        *((path, [path]) for path in ("x/a.bash", "x/a.ps1", "x/a.zsh", "x/a.rb")),
        ("bin/a.sh", ["bin/a.sh"]),
        # Without a suffix: the command word, under .claude/.
        (".claude/hooks/a", [".claude/hooks/a"]),
        ("./.claude/hooks/a --flag", [".claude/hooks/a"]),
        ("$CLAUDE_PROJECT_DIR/.claude/hooks/a", [".claude/hooks/a"]),
        ("A=1; B=2 timeout 5 .claude/hooks/a", [".claude/hooks/a"]),
        ("uv run python x/a.py", ["x/a.py"]),
        ("uv run x/a.py", ["x/a.py"]),
        ("uv run --frozen --no-sync python x/a.py", ["x/a.py"]),
        ("uv run --script x/a.py", ["x/a.py"]),
        ("poetry run python -Bu x/a.py", ["x/a.py"]),
        ("python3 -I -Es -S -OO x/a.py", ["x/a.py"]),
        ("pwsh x/a.ps1", ["x/a.ps1"]),
        ("npx tsx x/a.ts", ["x/a.ts"]),
        ("bun run x/a.ts", ["x/a.ts"]),
        ("bun x/a.ts", ["x/a.ts"]),
        ("deno run -A --allow-read x/a.ts", ["x/a.ts"]),
        ("bash -eu -x x/a.sh", ["x/a.sh"]),
        ("env/bin/python x/a.py", ["x/a.py"]),
        ("python.exe x/a.py", ["x/a.py"]),
        ("timeout 5 bash x/a.sh", ["x/a.sh"]),
        ("nohup timeout 1.5m x/a.sh", ["x/a.sh"]),
        ("command x/a.sh", ["x/a.sh"]),
        ("2>/dev/null x/a.sh", ["x/a.sh"]),
        ("/usr/bin/env A=1 bash x/a.sh", ["x/a.sh"]),
        ("A=1 B=2 x/a.sh", ["x/a.sh"]),
        ("A=${B:-$C}/d$E x/a.sh", ["x/a.sh"]),
        ("true && x/a.sh || x/b.sh; . x/c.sh | tee x/d.sh", ["x/a.sh", "x/b.sh", "x/c.sh"]),
        ("true\nx/a.sh", ["x/a.sh"]),
        ("bash \\\n x/a.sh", ["x/a.sh"]),
        ("if true; then x/a.sh; fi", ["x/a.sh"]),
        ("(x/a.sh)", ["x/a.sh"]),
        ("cat < x/in.sh > x/out.sh 2>&1", []),
        ("x/a.sh>x/out", ["x/a.sh"]),
        ("x/a.sh&<y x/b.sh", ["x/a.sh", "x/b.sh"]),
        ('cd "$CLAUDE_PROJECT_DIR" && ./x/a.sh && $CLAUDE_PROJECT_DIR/b.sh', ["b.sh"]),
        ("command cd y && ./x/a.sh; bash $CLAUDE_PROJECT_DIR/b.sh", ["b.sh"]),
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
        *("node_modules/.bin/a.js", ".venv/bin/a.py", "venv/a.py", "vendor/bin/a.sh"),
        *(".tox/py/bin/a.py", ".nox/a/b.py", "env/bin/a.py", ".env/bin/a.py", "build/a.sh"),
        *("x/dist/a.js", "target/debug/a.sh", "__pypackages__/a.py", "out/a.js", "_build/a.sh"),
        *(".build/a.sh", "bazel-bin/x/a.sh", "ios/Pods/x/a.sh", ".pixi/envs/a.py"),
        # Without a suffix: perhaps built or installed, or an argument.
        *("x/tool", "./bin/golangci-lint run", "$CLAUDE_PROJECT_DIR/x/tool", "y/.claude/tool"),
        ".claude-plugin/bin/tool",
        *("Pods/SwiftFormat/swiftformat .", ".build/release/hook", ".claude/../x/tool"),
        *("bash .claude/hooks/a", "echo .claude/hooks/a", "cd y; .claude/hooks/a"),
        # Run somewhere else, or not at all.
        "docker compose exec -T api python x/a.py",
        "docker run --rm img bash /b.sh x/a.sh",
        "ssh host bash x/a.sh",
        "echo Run bash x/a.sh first",
        "git grep -q python x/a.py",
        "jq -r .x | xargs -I{} bash x/a.sh {}",
        # An option that is not known may take a value or change the directory.
        *("node -r x/b.js x/a.js", "node --require x/b.js x/a.js", "env -S 'bash x/a.sh'"),
        *("uv run --directory y python x/a.py", "poetry -C y run python x/a.py"),
        *("env -C y python x/a.py", "bash -o pipefail x/a.sh", "timeout -k 5 9 x/a.sh"),
        *("pnpm --dir y exec node x/a.js", "npm --prefix y exec -- node x/a.js"),
        *("npx x/a.js", "bun test x/a.ts", "uv run", "bash", "uv run .claude/a"),
        # A directory that is not known.
        *("cd y && x/a.sh", "pushd y; x/a.sh", "(cd y && x/a.sh)", "{ cd y; x/a.sh; }"),
        *("command cd y && x/a.sh", "builtin cd y && x/a.sh", "if cd y; then x/a.sh; fi"),
        *('eval "cd y"; x/a.sh', "CLAUDE_PROJECT_DIR=/y; $CLAUDE_PROJECT_DIR/x/a.sh"),
        *("%CLAUDE_PROJECT_DIR%/x/a.cmd", 'python "%CLAUDE_PROJECT_DIR%/x/a.py"'),
        # Quoted operators, and constructs that are not followed.
        *('grep -c "|" x/a.md', "grep -v ';' x/a.txt", "find y -exec x/a.sh {} \\;"),
        *('files=(x/a.py x/b.py); ruff check "${files[@]}"', "bash <(curl -L x.org/x/a.sh)"),
        *("echo $((x/a.sh))", "echo !(x/a.sh)", "X=`cat x/b.sh y` true"),
        *("echo $(cat) x/a.sh", "echo $(cat)>y x/a.sh", "echo $(cat)&>y x/a.sh"),
        "echo a \\\n x/a.sh",
        "X=${Y:-a x/b.sh c} true",
        # Perhaps the value of a setting, which must not be shown.
        *("API-KEY=se/cret ./x/a.sh", "KEYS=(se/cret)", "KEY= se/cret", "KEY=a se/cret x"),
        *("KEYS+=se/cret", "KEY=a; se/cret", "'x/a.sh --key se/cret'"),
        *("export API_KEY=abc;hunter/2abcd", "API-KEY=se/cret.sh"),
        "bash 'x/a.sh",
        "cat <<E\nx/a.sh\nE",
        "true # x/a.sh",
        "case y in y) x/a.sh;; esac",
        "case $f in a) true;; src/x.sh) true;; esac",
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
        "[ -d x ] && x/a.sh",
        "[ -e x ] || exit 0; bash x/a.sh",
        "command -v x/a.sh >/dev/null && x/a.sh",
        "ls x/a.sh >/dev/null 2>&1 && bash x/a.sh",
        "go build -o x/a.sh ./cmd && x/a.sh",
        "cp y/a.sh x/a.sh && bash x/a.sh",
        "git clone https://x.org/x x && x/a.sh",
        "./x/tool run && bash x/a.sh",
        "echo a\n>&2 ./x/tool run\nbash x/a.sh",
        "true;>x/a.sh cat y; bash x/a.sh",
        "curl -L x.org > x/a.sh && bash x/a.sh",
        "cat y > x/a.sh; bash x/a.sh",
        "cat y > a.sh; bash $CLAUDE_PROJECT_DIR/x/a.sh",
        'F=x/a.sh; cat y > "$F"; bash x/a.sh',
        'cat y > "$F"; bash x/a.sh',
        "cat < x/a.sh && x/a.sh",
        "grep -q y x/a.sh && x/a.sh",
        'X="$(make)"; x/a.sh',
        "X=$(make); x/a.sh",
        "cd y; $CLAUDE_PROJECT_DIR/x/a.sh",
    ],
)
def test_a_script_that_may_be_tested_for_or_created_is_guarded(command: str) -> None:
    text = json.dumps({"statusLine": {"command": command}})
    assert started_scripts(text) == [StartedScript("statusLine", "x/a.sh", 1, guarded=True)]


def test_a_sourced_script_may_change_the_directory() -> None:
    assert [script.guarded for script in started(". x/env.sh && x/a.sh")] == [False, True]


@pytest.mark.parametrize(
    "command",
    [
        "cat | bash x/a.sh",
        "jq -r .x | python x/a.sh",
        "mkdir -p logs && bash x/a.sh",
        *("bash x/a.sh || true", "x/a.sh || exit 0", "x/a.sh 2>/dev/null || echo b >&2"),
        # After the "||" stands nothing that could take the script's place.
        *("x/a.sh || false", "x/a.sh || { echo b >&2; exit 1; }", "x/a.sh || A=1"),
        *("x/a.sh || (exit 1)", "x/a.sh || (echo b)", "x/a.sh || :", "x/a.sh || printf b"),
        *("x/a.sh || set +e", "x/a.sh || export A=b", "x/a.sh || umask 022"),
        "if x/a.sh || true; then echo b; fi",
        "while x/a.sh || false; do echo b; done",
        # The same where the script's result is tested, and where it is not.
        *("if x/a.sh; then echo b; fi", "if ! x/a.sh; then exit 1; fi", "! x/a.sh && echo b"),
        *("until x/a.sh; do echo b; done", "while x/a.sh; do true; done"),
        *("if cat | x/a.sh; then echo b; fi", "if (x/a.sh); then echo b; fi"),
        *("if ! (x/a.sh) then echo b; fi", "if ! (x/a.sh) then exit 1; fi"),
        *("x/a.sh; if true; then tool; fi", "x/a.sh; ! tool", "echo if; x/a.sh; tool"),
        *("{ x/a.sh; }; tool", "time x/a.sh; tool", "x/a.sh; exit 0; tool", "x/a.sh && exit 0"),
        *("x/a.sh && echo exit; tool", "x/a.sh && true; tool", "x/a.sh; tool"),
        # A "$?" with nothing behind it that could take the script's place, or before the script.
        "x/a.sh; if [ $? -ne 0 ]; then echo failed >&2; exit 2; fi",
        *("x/a.sh; exit $?", "x/a.sh; rc=$?; echo done; exit $rc", "true; rc=$?; x/a.sh; y"),
        *("x/a.sh $?; tool", 'x/a.sh; echo "$X?"; tool'),
        "bash x/a.sh && [ -f x/a.sh ]",
        "set -e; umask 022; export A=b; echo a; printf b; grep c d; true; : ; x/a.sh",
        "X=$(cat) && x/a.sh",
        "A=1\nx/a.sh",
        "echo a >> y/log; x/a.sh",
        *("x/a.sh &>log", "(x/a.sh)>log"),
    ],
)
def test_a_script_after_harmless_commands_is_not_guarded(command: str) -> None:
    assert started(command) == [StartedScript("hooks.Stop", "x/a.sh", 1, guarded=False)]


@pytest.mark.parametrize(
    "command",
    ["x/a.sh && y/a.sh", "x/a.sh;>log y/a.sh", "x/a.sh\n>&2 y/a.sh", "x/a.sh&&>log y/a.sh"],
)
def test_a_started_script_does_not_guard_the_next(command: str) -> None:
    assert [script.guarded for script in started(f"{command}; x/b.sh")] == [False] * 3


@pytest.mark.parametrize(
    ("command", "guarded"),
    [
        ("bash x/a.sh 2>/dev/null || bash x/b.sh", [True, False]),
        ("x/a.sh||x/b.sh ||\n exec x/c.sh", [True, True, False]),
        ("x/a.sh $(cat) || x/b.sh", [True, False]),
        ("x/a.sh ||>log x/b.sh", [True, False]),
        ("(x/a.sh)>log || x/b.sh", [True, False]),
        ("x/a.sh || .claude/b", [True, False]),
        ("x/a.sh || bash $HOME/b.sh", [True]),
        ("x/a.sh || x/a.sh || x/b.sh", [True, True, False]),
        # Whatever stands between, the "||" may belong to the script.
        ("x/a.sh && echo a |& cat || x/b.sh", [True, False]),
        ("x/a.sh\ntrue || x/b.sh", [True, False]),
        ("x/a.sh || echo b || x/b.sh", [True, False]),
        ("x/a.sh || echo b; x/b.sh", [True, False]),
        ("x/a.sh || cat | x/b.sh", [True, False]),
        ("{ x/a.sh; } || x/b.sh", [True, True]),
        ("x/a.sh && { echo ok; } || x/b.sh", [True, True]),
        ("(\nx/a.sh\n) || (x/b.sh)", [True, False]),
        ("x/a.sh || { echo b >&2; x/b.sh; }", [True, False]),
        ("x/a.sh || if [ -f x/b.sh ]; then x/b.sh; fi", [True, True]),
        ("x/a.sh || { cd y && bash $CLAUDE_PROJECT_DIR/x/b.sh; }", [True, True]),
        # A fallback need not be a script that is recognised.
        ("x/a.sh || bash -l x/b.sh", [True]),
        ("x/a.sh || bash -c x/b.sh", [True]),
        ("x/a.sh || bash -c 'x/b.sh --quiet'", [True]),
        ("x/a.sh || env -i x/b.sh", [True]),
        ("x/a.sh || nice x/b.sh", [True]),
        ("x/a.sh || timeout -k 1 5 x/b.sh", [True]),
        ("x/a.sh || python3 -X utf8 x/p.py", [True]),
        ("x/a.sh || ./bin/tool", [True]),
        ("x/a.sh || npm run lint", [True]),
        ("x/a.sh || true; npm test", [True]),
        # These may print what the script would have.
        ("x/a.sh || jq -r .model", [True]),
        ("x/a.sh || cat", [True]),
        ("x/a.sh || cat y/default.txt", [True]),
        ("x/a.sh || grep -o m", [True]),
        ("x/a.sh || mkdir -p y", [True]),
        # A substitution can run anything, wherever it stands.
        ('x/a.sh || echo "$(tool)"', [True]),
        ("x/a.sh || printf '%s\\n' \"$(tool)\"", [True]),
        ('x/a.sh || { V="$(tool)"; echo "$V"; }', [True]),
        ('x/a.sh || x/a.sh "$(tool)"', [True, True]),
        ('x/a.sh || echo b > "$(tool)"', [True]),
        ("x/a.sh || echo $(echo b) c", [True]),
        ("x/a.sh || V=$(echo b) tool", [True]),
        ("x/a.sh || echo $(<y/default.txt)", [True]),
        ("x/a.sh || printf $(<y/b.txt)", [True]),
        ("x/a.sh || echo b > $(echo y/log)", [True]),
        ("x/a.sh || $(echo tool)", [True]),
        ("if ! x/a.sh; then V=$(echo b) tool; fi", [True]),
        ("x/a.sh || eval tool", [True]),
        ("(x/a.sh)||tool", [True]),
        # What follows runs only when the exit is not reached.
        ("x/a.sh && exit 0; tool", [True]),
        ("(x/a.sh)&&exit; tool", [True]),
        ("x/a.sh; [ $? = 0 ] && exit; tool", [True]),
        ("x/a.sh && echo b && exit 0; tool", [True]),
        # The script's result is tested later.
        ("x/a.sh; if [ $? -ne 0 ]; then tool; fi", [True]),
        ("x/a.sh; [ $? -ne 0 ] && tool", [True]),
        ("x/a.sh; [ ${?} -ne 0 ] && tool", [True]),
        ("x/a.sh; if [ $? -eq 0 ]; then exit 0; fi; tool", [True]),
        ("x/a.sh; rc=$?; if [ $rc -ne 0 ]; then tool; fi; exit $rc", [True]),
        # Without a "||", where a result is tested before.
        ("if ! x/a.sh; then tool; fi", [True]),
        ("if x/a.sh; then true; else tool; fi", [True]),
        ("if true; then true; elif x/a.sh; then true; else tool; fi", [True]),
        ("! x/a.sh && tool", [True]),
        ("until x/a.sh; do tool; done", [True]),
        ("while ! x/a.sh; do tool; done", [True]),
        ("while x/a.sh; do true; done; tool", [True]),
        ('if ! x/a.sh; then echo "$(tool)"; fi', [True]),
        ("if ! x/a.sh; then x/b.sh; x/c.sh; fi", [True, True, False]),
        ("if (x/a.sh); then tool; fi", [True]),
        ("! (x/a.sh) && tool", [True]),
        ("if ! (x/a.sh) then tool; fi", [True]),
        ("if (x/a.sh) then true; else tool; fi", [True]),
        ("if x/a.sh; then true; else tool; fi; if true; then echo b; fi", [True]),
        ("{ ! x/a.sh; } && tool", [True]),
        ("if cat | x/a.sh; then true; else tool; fi", [True]),
        ("if true && x/a.sh; then true; else tool; fi", [True]),
        ("if x/a.sh; then x/b.sh; fi; tool", [True, True]),
        ("x/a.sh; if x/b.sh; then true; fi; tool", [False, True]),
        # The same path from another directory is another script.
        ("$CLAUDE_PROJECT_DIR/x/a.sh || (cd y && x/a.sh)", [True]),
        ("$CLAUDE_PROJECT_DIR/x/a.sh || { cd y; ./x/a.sh; }", [True]),
        # No other command after a later "||". The second try is guarded because the first names it.
        ("x/a.sh || x/a.sh", [False, True]),
        ("./x/a.sh || x/a.sh", [False, True]),
        ("x/a.sh || $CLAUDE_PROJECT_DIR/x/a.sh", [False, True]),
        ("if ! x/a.sh; then x/a.sh; fi", [False, True]),
        ("x/a.sh; x/b.sh || true", [False, False]),
        ("x/a.sh | x/b.sh", [False, False]),
        ("true || x/a.sh; x/b.sh", [False, False]),
    ],
)
def test_a_script_with_a_possible_fallback_is_guarded(command: str, guarded: list[bool]) -> None:
    assert [script.guarded for script in started(command)] == guarded


@pytest.mark.parametrize(
    ("switch", "guarded"),
    [
        ({"disableAllHooks": True}, True),
        *(({"disableAllHooks": value}, False) for value in (False, None, 1, "true", [True])),
        ({"env": {"disableAllHooks": True}}, False),
    ],
)
def test_every_script_is_guarded_when_all_hooks_are_off(
    switch: dict[str, object], guarded: bool
) -> None:
    hooks = {"Stop": [{"hooks": [{"command": "x/a.sh"}]}]}
    text = json.dumps({**switch, "hooks": hooks, "statusLine": {"command": "x/b.sh"}})
    assert started_scripts(text) == [
        StartedScript("hooks.Stop", "x/a.sh", 1, guarded=guarded),
        StartedScript("statusLine", "x/b.sh", 1, guarded=guarded),
    ]


def test_arguments_are_taken_without_a_shell() -> None:
    assert scripts("bash", args=["x/a.sh", 3]) == ["x/a.sh"]
    assert scripts(".claude/tool", args=["x/a.sh"]) == [".claude/tool"]
    # Not found, but it may be a whole command line with a secret in it.
    assert scripts("x/a.sh && x/b.sh", args=[]) == []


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
    "unit",
    [
        *("a", "a ", "a;", "'", "\\", "$(", "-f x/a.sh;", "x/a.sh;", "A=1 "),
        *("'|", "|", "echo x/a.sh;", "bash -e ", "> x/a.sh ", "A=${", "x/a.sh||"),
        *("cd y||", "true;x||", "x/a.sh || tool; ", "if ! x/a.sh; then tool; fi; "),
        "x/a.sh; [ $? = 0 ]; ",
    ],
)
def test_a_hostile_command_is_read_quickly(check_linear: Callable[..., None], unit: str) -> None:
    check_linear(scripts, lambda size: unit * (size // len(unit)), 130_000)


def test_many_different_fallbacks_are_read_quickly() -> None:
    command = "||".join(f"x/{number}.sh" for number in range(11_000))
    start = time.process_time()
    found = started(command)
    assert time.process_time() - start < 10
    assert [script.guarded for script in found] == [True] * 10_999 + [False]


def test_many_hooks_are_read_quickly() -> None:
    hooks = [{"command": f"x/{number}.sh"} for number in range(30_000)]
    text = json.dumps({"hooks": {"Stop": [{"hooks": hooks}]}}, indent=1)
    start = time.process_time()
    found = started_scripts(text)
    assert time.process_time() - start < 20
    assert len(found) == 30_000
    assert text.split("\n")[found[-1].line - 1].strip() == '"command": "x/29999.sh"'


def test_an_unclosed_string_is_refused_quickly() -> None:
    start = time.process_time()
    with pytest.raises(_errors.SetupError, match="is not valid JSON"):
        started_scripts('"' + '\\"' * 200_000)
    assert time.process_time() - start < 10
