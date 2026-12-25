"""Properties of the whole survey over generated setups: read-only, repeatable, stable, sound."""

from __future__ import annotations

import json
import os
import tempfile
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from io import BytesIO, TextIOWrapper
from pathlib import Path
from typing import TYPE_CHECKING

from hypothesis import given, settings
from hypothesis import strategies as st

from black_temple import Rule, load_setup, survey
from black_temple.__main__ import main
from black_temple._exit_codes import ExitCode
from black_temple._findings import ERROR, KINDS
from black_temple._setup.hooks import SETTINGS
from black_temple._setup.rules import normalise

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    Block = tuple[str | None, str]  # a heading, if any, and one rule

NOISE = st.text(
    st.sampled_from("ab -*_`~#[]()<>!@\\|1.\n\r\0é\u2028") | st.characters(codec="utf-8"),
    max_size=30,
)
WORDS = st.text(alphabet="abc ", min_size=1, max_size=12).map(str.strip).filter(bool)
TITLES = st.text(st.characters(codec="utf-8", exclude_characters="\r\n"), max_size=12)
HEADINGS = (
    st.sampled_from(["# Style", "## Hard *rules* ##"])
    | TITLES.map("## {}".format)
    | WORDS.map("{}\n---".format)
)
# Each is exactly one rule wherever it stands between blank lines. Some are equal once normalised.
RULES = WORDS.map("- {}".format) | st.sampled_from(
    [
        "Be concise.",
        "* **Be concise.**",
        "- Every test lives under the tests directory.",
        "7. Every test lives\n   under the _tests_ directory.",
        "- Follow [the style](docs/style.md#style), [that](docs/style.md#gone) and [this](#style).",
        "- A\n  - Nested: [old](docs/gone.md), [older](docs/gone.md)\n    1. and `docs/gone.md`.",
        "1. Read [the guide](references/guide.md) and `tools/check.py`.",
        "See [a](%ff.md), [b](a%00.md) and [c](<docs/no file.md>)\nbefore you edit `src/gone.py`.",
        "@docs/style.md",
        "@AGENTS.md and @docs/gone.md",
        "| Task | Command |\n|---|---|\n| Build | `npm run build` or `npm run gone` |",
        "Before a commit:\n\n```sh\nmake test && make gone\nuv run python tools/gone.py\n```",
        "- Check:\n\n  ```\n  $ python tools/check.py; npm run build\n  ```",
    ]
)
NO_RULES = st.sampled_from(
    [
        "---\nname: s\ndescription: A skill\n---",
        "<!-- a comment\n\n- [not a link](docs/gone.md) -->",
        "```\nnever closed",
    ]
)
MARKDOWN = st.builds(
    lambda separator, blocks: separator.join(blocks),
    st.sampled_from(["\n\n", "\n", "\r\n"]),
    st.lists(RULES | HEADINGS | NO_RULES | NOISE, max_size=8),
)
JSON = st.recursive(
    st.none() | st.integers() | WORDS,
    lambda inner: (
        st.lists(inner, max_size=2)
        | st.dictionaries(st.sampled_from(["hooks", "Stop", "command", "scripts"]), inner)
    ),
    max_leaves=5,
).map(json.dumps)
COMMANDS = st.sampled_from(
    [
        "python tools/check.py",
        'sh "$CLAUDE_PROJECT_DIR"/tools/gone.sh',
        "[ -f tools/gone.sh ] && sh tools/gone.sh",
        "echo 'never closed",
    ]
)
HOOKS = st.lists(COMMANDS, min_size=1, max_size=3).map(
    lambda commands: json.dumps(
        {"hooks": {"Stop": [{"hooks": [{"command": command} for command in commands]}]}}, indent=1
    )
)
SETUPS = st.fixed_dictionaries(
    {".claude/rules/tests.md": MARKDOWN},  # so that there always is a setup
    optional={
        "CLAUDE.md": MARKDOWN,
        "AGENTS.md": MARKDOWN,
        "src/CLAUDE.md": MARKDOWN,
        "docs/style.md": MARKDOWN,
        ".claude/skills/s/SKILL.md": MARKDOWN,
        ".claude/skills/s/references/guide.md": MARKDOWN,
        SETTINGS: HOOKS | JSON,
        ".mcp.json": JSON,
        "package.json": st.just('{"scripts": {"build": "tsc"}}') | JSON | NOISE,
        "Makefile": st.sampled_from(["test:\n\tpytest\n", "include x.mk\n"]) | NOISE,
        "tools/check.py": st.just(""),
    },
)
BLOCKS = st.tuples(st.none() | HEADINGS, RULES)
DOCUMENTS = st.lists(BLOCKS, min_size=1, max_size=6)


@contextmanager
def written(files: Mapping[str, str]) -> Iterator[Path]:
    """Write files, in the order given, below a directory of their own."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_bytes(text.encode())
        yield root


def run(root: Path) -> int:
    """Run the command; whatever its exit code, it never crashes."""
    output, errors = (TextIOWrapper(BytesIO(), encoding="utf-8") for _ in range(2))
    with redirect_stdout(output), redirect_stderr(errors):
        code = main(["survey", str(root)])
    errors.seek(0)
    assert "internal error" not in errors.read()
    return code


def rules_of(document: list[Block]) -> tuple[Rule, ...]:
    text = "\n\n".join(part for block in document for part in block if part is not None)
    with written({"CLAUDE.md": text}) as root:
        rules = load_setup(root).rules
    assert len(rules) == len(document)
    return rules


@settings(deadline=None)
@given(SETUPS, st.none() | NOISE)
def test_the_command_changes_nothing(setup: dict[str, str], broken: str | None) -> None:
    files = setup if broken is None else setup | {SETTINGS: broken}
    with written(files) as root:
        for path in files:
            os.utime(root / path, (10**9, 10**9))  # long ago, so that any write shows

        def state() -> dict[Path, tuple[int, bytes] | None]:
            return {
                path: (path.stat().st_mtime_ns, path.read_bytes()) if path.is_file() else None
                for path in root.rglob("*")
            }

        before = state()
        run(root)
        assert state() == before


@settings(deadline=None)
@given(SETUPS, st.data())
def test_the_same_setup_gives_the_same_report(setup: dict[str, str], data: st.DataObject) -> None:
    def report(root: Path) -> tuple[object, ...]:
        loaded = load_setup(root)
        return loaded.files, loaded.rules, survey(loaded)

    reordered = dict(data.draw(st.permutations(list(setup.items()))))
    with written(setup) as one, written(reordered) as other:
        first = report(one)
        assert report(one) == first
        assert report(other) == first


@settings(deadline=None)
@given(SETUPS)
def test_every_report_is_sound(setup: dict[str, str]) -> None:
    with written(setup) as root:
        loaded = load_setup(root)
        findings = survey(loaded)
        code = run(root)
        # An empty file has one line, as in an editor.
        lines = {
            file.path: (root / file.path).read_text(encoding="utf-8").count("\n") + 1
            for file in loaded.files
        }
    in_order = sorted(set(findings), key=lambda f: (f.path, f.line, f.kind, f.message))
    assert list(findings) == in_order
    assert all(KINDS[f.kind] == f.severity for f in findings)
    assert all(1 <= f.line <= lines[f.path] for f in findings)
    assert len({rule.id for rule in loaded.rules}) == len(loaded.rules)
    broken = any(f.severity == ERROR for f in findings)
    assert code == (ExitCode.FINDINGS if broken else ExitCode.NOTHING)


@settings(deadline=None)
@given(DOCUMENTS, st.data())
def test_renaming_headings_keeps_every_identifier(
    document: list[Block], data: st.DataObject
) -> None:
    renamed = [(data.draw(HEADINGS) if heading else None, rule) for heading, rule in document]
    assert [rule.id for rule in rules_of(renamed)] == [rule.id for rule in rules_of(document)]


@settings(deadline=None)
@given(DOCUMENTS, st.integers(0, 1), st.lists(BLOCKS, max_size=1), st.data())
def test_changing_one_rule_keeps_the_identifiers_of_the_others(
    document: list[Block], removed: int, added: list[Block], data: st.DataObject
) -> None:
    # One removed and one added is an edit.
    start = data.draw(st.integers(0, len(document) - removed))
    old = rules_of(document)
    new = rules_of([*document[:start], *added, *document[start + removed :]])
    old_end, new_end = start + removed, start + len(added)
    changed = {normalise(rule.text) for rule in (*old[start:old_end], *new[start:new_end])}
    others = zip(old[:start] + old[old_end:], new[:start] + new[new_end:], strict=True)
    # Identical rules are numbered in order, so a change to one may renumber the rest.
    assert all(a.id == b.id for a, b in others if normalise(a.text) not in changed)
