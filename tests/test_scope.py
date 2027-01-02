"""The scope: what an entry matches, what a task has by default, and what no task exercises."""

from __future__ import annotations

import dataclasses
import datetime as dt
from typing import TYPE_CHECKING

import pytest

from black_temple import load_setup
from black_temple._errors import ExperimentError
from black_temple._judge import Judge, Outcome
from black_temple._record import Trial, record, record_text
from black_temple._redact import Redactor
from black_temple._runner.contract import Session
from black_temple._scope import matching, scope
from black_temple._setup.rules import split
from black_temple._task import Task

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from black_temple._setup.rules import Rule

SETUP = {
    "CLAUDE.md": "@docs/a.md\n\n- Top.\n- Twice.\n- Twice.\n",
    "docs/a.md": "Imported. @b.md\n",
    "docs/b.md": "Imported by an import.\n",
    "docs/unread.md": "Nobody loads this.\n",
    ".claude/CLAUDE.md": "In the folder.\n",
    ".claude/rules/always.md": "---\ndescription: the paths: of files\n---\nAlways.\n",
    ".claude/rules/deep/plain.md": "Deep.\n\npaths: are only named here.\n",
    ".claude/rules/some.md": "---\npaths:\n  - 'src/**'\n---\nFor some files.\n",
    ".claude/rules/quoted.md": "---\n\"paths\": 'src/**'\n---\nFor some files too.\n",
    ".claude/skills/s/SKILL.md": "- A skill.\n- Its second rule.\n",
    ".claude/skills/s/references/r.md": "Its reference.\n",
    ".claude/agents/g.md": "An agent.\n",
    ".claude/commands/c.md": "A command.\n",
    ".claude/output-styles/o.md": "A style.\n",
    "nested/CLAUDE.md": "Nested. @only.md\n",
    "nested/only.md": "Imported by the nested one.\n",
    "nested/.claude/rules/n.md": "A nested rules file.\n",
}
AT_START = {
    "CLAUDE.md",
    "docs/a.md",
    "docs/b.md",
    ".claude/CLAUDE.md",
    ".claude/rules/always.md",
    ".claude/rules/deep/plain.md",
}


def task(*rules: str, name: str = "note") -> Task:
    return Task(name, "Go.", 1, 9, (Judge("file-exists", path="a"),), rules or None)


def paths(rules: tuple[Rule, ...]) -> set[str]:
    return {rule.path for rule in rules}


def by_default(root: Path) -> set[str]:
    return paths(scope(load_setup(root), [task()]).exercised["note"])


def test_the_default_is_what_every_session_loads(
    root: Path, write: Callable[[dict[str, str]], None]
) -> None:
    write(SETUP)
    setup = load_setup(root)
    found = scope(setup, [task()])
    assert found.exercised["note"] == tuple(r for r in setup.rules if r.path in AT_START)
    assert found.unexercised(setup.rules) == {
        ".claude/agents/g.md": 1,
        ".claude/commands/c.md": 1,
        ".claude/output-styles/o.md": 1,
        ".claude/rules/quoted.md": 1,
        ".claude/rules/some.md": 1,
        ".claude/skills/s/SKILL.md": 2,
        ".claude/skills/s/references/r.md": 1,
        "nested/.claude/rules/n.md": 1,
        "nested/CLAUDE.md": 1,
        "nested/only.md": 1,
    }


def test_what_a_file_loaded_at_the_start_imports_counts_whatever_it_is(
    root: Path, write: Callable[[dict[str, str]], None]
) -> None:
    write(SETUP | {"CLAUDE.md": "@.claude/rules/some.md @nested/CLAUDE.md\n"})
    assert {".claude/rules/some.md", "nested/CLAUDE.md", "nested/only.md"} <= by_default(root)


def test_an_agents_md_counts_only_where_it_is_read(
    root: Path, write: Callable[[dict[str, str]], None]
) -> None:
    write({"AGENTS.md": "Read.", "nested/AGENTS.md": "Nested."})
    assert by_default(root) == {"AGENTS.md"}
    # Now the nested file alone loads it, which no session does at its start.
    write({"CLAUDE.md": "Instead.", "nested/CLAUDE.md": "@../AGENTS.md"})
    assert "AGENTS.md" in paths(load_setup(root).rules)
    assert by_default(root) == {"CLAUDE.md"}


def test_a_link_stands_for_the_file_it_leads_to(
    root: Path, write: Callable[[dict[str, str]], None], link: Callable[[str, str], None]
) -> None:
    write({"AGENTS.md": "@docs/a.md\n\nLinked.", "docs/a.md": "Imported."})
    write({".claude/skills/s/SKILL.md": "Both a skill and a rules file."})
    link("CLAUDE.md", "AGENTS.md")
    link(".claude/rules/r.md", "../skills/s/SKILL.md")
    link("nested/CLAUDE.md", "../AGENTS.md")
    assert by_default(root) == {".claude/skills/s/SKILL.md", "AGENTS.md", "docs/a.md"}
    setup = load_setup(root)
    assert paths(matching(setup, "CLAUDE.md")) == {"AGENTS.md"}
    assert paths(matching(setup, "nested/")) == {"AGENTS.md"}
    assert paths(matching(setup, ".claude/rules/")) == {".claude/skills/s/SKILL.md"}


def test_an_entry_names_a_file_a_folder_or_a_rule(
    root: Path, write: Callable[[dict[str, str]], None]
) -> None:
    write(SETUP)
    setup = load_setup(root)
    skill = {".claude/skills/s/SKILL.md", ".claude/skills/s/references/r.md"}
    assert paths(matching(setup, ".claude/skills/s/SKILL.md")) == {".claude/skills/s/SKILL.md"}
    assert paths(matching(setup, ".claude/skills/")) == skill
    assert paths(matching(setup, "./docs/a.md")) == {"docs/a.md"}
    assert matching(setup, "./") == setup.rules
    for rule in setup.rules:
        assert matching(setup, rule.id) == (rule,)


@pytest.mark.parametrize(
    "entry",
    [
        "docs/unread.md",  # there, but no part of the setup
        "docs",
        "doc/",
        "/",
        "DOCS/a.md",
        "../root/CLAUDE.md",
        "CLAUDE.md/",
        "CLAUDE.md#0000000000",
        " ",
    ],
)
def test_an_entry_that_matches_nothing_is_an_error(
    root: Path, write: Callable[[dict[str, str]], None], entry: str
) -> None:
    write(SETUP)
    with pytest.raises(ExperimentError, match=r"^task b: .* matches no rule .*\. Name a file"):
        scope(load_setup(root), [task(), task("CLAUDE.md", entry, name="b")])


def test_the_error_shows_an_entry_safely(
    root: Path, write: Callable[[dict[str, str]], None]
) -> None:
    write(SETUP)
    with pytest.raises(ExperimentError) as caught:
        scope(load_setup(root), [task(f"\x1b[31m{'a' * 1000}")])
    assert str(caught.value).startswith("task note: \\x1b[31maaa")
    assert len(str(caught.value)) < 400


def test_a_named_scope_replaces_the_default_and_the_rest_is_counted(
    root: Path, write: Callable[[dict[str, str]], None]
) -> None:
    write({name: SETUP[name] for name in ("CLAUDE.md", "docs/a.md", "docs/b.md")})
    write({".claude/skills/s/SKILL.md": SETUP[".claude/skills/s/SKILL.md"]})
    setup = load_setup(root)
    skill, *_ = matching(setup, ".claude/skills/")
    # In any order, and more than once: a rule is in the scope once, in its place.
    tasks = [task("docs/", skill.id, "docs/a.md", skill.id), task("docs/b.md", name="b")]
    found = scope(setup, tasks)
    assert [r.path for r in found.exercised["note"]] == [skill.path, "docs/a.md", "docs/b.md"]
    assert [r.path for r in found.exercised["b"]] == ["docs/b.md"]
    assert found.unexercised(setup.rules) == {".claude/skills/s/SKILL.md": 1, "CLAUDE.md": 3}


def test_a_repeated_rule_is_named_by_its_own_identifier(
    root: Path, write: Callable[[dict[str, str]], None]
) -> None:
    write({"CLAUDE.md": SETUP["CLAUDE.md"]})
    setup = load_setup(root)
    _, first, second = split("CLAUDE.md", SETUP["CLAUDE.md"])
    assert second.id == f"{first.id}-2"
    assert matching(setup, first.id) == (first,)
    found = scope(setup, [task(second.id)])
    assert found.exercised["note"] == (second,)
    assert found.unexercised(setup.rules) == {"CLAUDE.md": 2}


def test_a_setup_without_anything_loaded_at_the_start_leaves_the_default_empty(
    root: Path, write: Callable[[dict[str, str]], None]
) -> None:
    write({".claude/agents/g.md": "An agent."})
    setup = load_setup(root)
    found = scope(setup, [task()])
    assert found.exercised == {"note": ()}
    assert found.unexercised(setup.rules) == {".claude/agents/g.md": 1}


def test_the_rules_of_a_task_are_not_in_its_record(root: Path) -> None:
    trial = Trial(
        task=task(),
        number=1,
        setup_hash="9b74",
        setup_files=1,
        runner="scripted",
        settings={},
        session=Session(),
        changes=(),
        outcome=Outcome.PASSED,
        judged=(),
        reason=None,
        message=None,
        started=dt.datetime(2026, 12, 31, tzinfo=dt.UTC),
        seconds=1.0,
    )
    named = dataclasses.replace(trial, task=task("CLAUDE.md"))
    redactor = Redactor((), root, environment={})
    assert record_text(record(named, redactor)) == record_text(record(trial, redactor))
