"""The survey: what each kind reports, and what it leaves alone."""

from __future__ import annotations

import json
import os
import sys
from typing import TYPE_CHECKING

import pytest

from black_temple import _errors, _findings
from black_temple._setup.model import load_setup
from black_temple._survey.survey import survey

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from black_temple._setup.model import Setup

    Write = Callable[[dict[str, str]], None]
    Link = Callable[[str, str], None]

SECRET = "sk-hunter2"  # noqa: S105  # planted, to prove that no message repeats it
LINK_ADVICE = "leads nowhere; fix the path or remove the link"
ANCHOR_ADVICE = "names no heading there; fix the part after the #"
COMMAND_ADVICE = "correct the command or add what it names"
SKILL = ".claude/skills/s/SKILL.md"
STYLE = ".claude/skills/s/references/style.md"


def found(root: Path, kind: str) -> list[tuple[str, int, str]]:
    findings = survey(load_setup(root))
    return [(f.path, f.line, f.message) for f in findings if f.kind == kind]


@pytest.mark.parametrize(
    ("text", "line", "message"),
    [
        ("a\n\n[x](b.md)", 3, f"the link to b.md {LINK_ADVICE}"),
        ("[x](docs/b%20c.md?raw=1#d)", 1, f"the link to docs/b%20c.md?raw=1#d {LINK_ADVICE}"),
        ("[x](a.md/b)", 1, f"the link to a.md/b {LINK_ADVICE}"),
        (
            "a\n@docs/b.md",
            2,
            "the import of @docs/b.md finds no file; fix the path or remove the import",
        ),
        (
            "@./b.py",
            1,
            "the import of @./b.py finds no file; fix the path or remove the import",
        ),
        ("    [x](c.md)\n\n[x](b.md)", 3, f"the link to b.md {LINK_ADVICE}"),
        ("[x](c&amp;d.md)", 1, f"the link to c&d.md {LINK_ADVICE}"),
        ("[x](c\u202ed.md)", 1, rf"the link to c\u202ed.md {LINK_ADVICE}"),
        ("[x](CLAUDE.local.md/b.md)", 1, f"the link to CLAUDE.local.md/b.md {LINK_ADVICE}"),
    ],
)
def test_a_dead_link_is_found(root: Path, write: Write, text: str, line: int, message: str) -> None:
    write({"CLAUDE.md": text, "a.md": ""})
    assert found(root, _findings.DEAD_LINK) == [("CLAUDE.md", line, message)]


@pytest.mark.parametrize(
    "target",
    [
        *("https://x.org/a.md", "mailto:a@x.org", "//x.org/a.md", "/a.md", "~/a.md"),
        *("<name>.md", "{name}.md", "$HOME/a.md", "docs/*.md", "../a.md", "docs/../../a.md"),
        *("%2e%2e/a.md", "C:%5Ca.md", "a%00.md", "a" * 5000),
        *("docs", "docs/", "docs/b%20c.md", "docs/b%20c.md?raw=1", "./docs/../docs", "#", ""),
        *("node_modules/p/README.md", "docs/image.png", "CLAUDE.local.md", "a&amp;b.md"),
        *(".claude/settings.local.json", "docs/CLAUDE.local.md"),
    ],
)
def test_a_link_that_is_not_certainly_dead_is_left_alone(
    root: Path, write: Write, target: str
) -> None:
    write({"docs/b c.md": "", "docs/image.png": "", "node_modules/p/README.md": "", "a&b.md": ""})
    links = f"[x](<{target}>) [x]({target})"
    write({"CLAUDE.md": f"{links} ![x](absent.png) `[x](absent.md)`"})
    assert found(root, _findings.DEAD_LINK) == []


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux takes any bytes as a name")
def test_a_link_to_a_name_that_is_not_utf_8_is_left_alone(root: Path, write: Write) -> None:
    (root / os.fsdecode(b"\xff.md")).touch()
    write({"CLAUDE.md": "[x](%FF.md)"})
    assert found(root, _findings.DEAD_LINK) == []


@pytest.mark.parametrize(
    "target",
    [
        *("alice", "types/node", "docs/b", "~/b.md", "/b.md", "../b.md", "<name>.md", "{b}.md"),
        *("$HOME/b.md", "docs/*.md", "https://x.org/b.md", "docs/b.md", "docs/b.md."),
        *("solana/web3.js", "types/chart.js", "alice.js", "config.json", "CLAUDE.local.md"),
        *("docs/CLAUDE.local.md", "./docs/b.md's", "./docs/b.md\u3002", "./docs"),
    ],
)
def test_an_import_that_is_not_certainly_dead_is_left_alone(
    root: Path, write: Write, target: str
) -> None:
    write({"CLAUDE.md": f"@{target}", "docs/b.md": ""})
    assert found(root, _findings.DEAD_LINK) == []


@pytest.mark.parametrize("path", ["vendor/lib/a.md", "vendor/lib/docs/b/a.md", "vendor/lib/a/"])
def test_an_empty_directory_may_be_a_submodule(root: Path, write: Write, path: str) -> None:
    write({"CLAUDE.md": f"[x]({path})\n\n@{path}"})
    (root / "vendor/lib").mkdir(parents=True)
    assert found(root, _findings.DEAD_LINK) == []
    write({"vendor/lib/README.md": ""})
    assert {line for _, line, _ in found(root, _findings.DEAD_LINK)} >= {1}


def test_only_the_instructions_import(root: Path, write: Write) -> None:
    write({".claude/rules/r.md": "@absent.md"})
    assert found(root, _findings.DEAD_LINK) == []


def test_nothing_is_said_about_what_a_link_out_of_the_root_leads_to(
    root: Path, write: Write, link: Link
) -> None:
    write({"../outside/there.md": "# There"})
    link("out", "../outside")
    link("gone.md", "../outside/gone.md")
    link("there.md", "../outside/there.md")
    write({"CLAUDE.md": "[x](out/there.md#y) [x](out/gone.md) [x](gone.md) [x](there.md#y)"})
    assert survey(load_setup(root)) == ()


def test_a_loop_of_links_is_left_alone(root: Path, write: Write, link: Link) -> None:
    link("a.md", "b.md")
    link("b.md", "a.md")
    write({"CLAUDE.md": "[x](a.md#y)"})
    assert survey(load_setup(root)) == ()


def test_links_in_a_linked_file_start_from_the_file_itself(
    root: Path, write: Write, link: Link
) -> None:
    write({"docs/rules.md": "[x](b.md) [x](c.md) `b.md`", "docs/b.md": ""})
    link(".claude/rules/r.md", "../../docs/rules.md")
    link(".claude/rules/s.md", "../../docs/rules.md")
    message = f"the link to c.md {LINK_ADVICE}"
    assert [(f.path, f.message) for f in survey(load_setup(root))] == [
        (".claude/rules/r.md", message)
    ]


@pytest.mark.parametrize(
    "target",
    [
        *("b.md#gone", "b.md#Gone", "docs/../b.md?x#gone", "#gone", "b.md#L10-gone", "b.md#fnord"),
        *("b.md#user-content-gone", "b.md#the", "b.md#there-1", "b.md#%E2%9C%85-gone"),
        *(
            "b.md#markdown-header-gone",
            "b.md#x-markdown-header-there",
            "b.md#readme-gone",
            "b.md#1",
        ),
        *("b.md#anchor-gone", "b.md#__tabbed_1", "b.md#readme-ov"),
        *("b.md#section-gone", "b.md#sections", "b.md#id", "b.md#id1-gone", "b.md#lines-gone"),
        *("b.md#L10,gone", "b.md#gone_1", "b.md#ov-file"),
    ],
)
def test_a_dead_anchor_is_found(root: Path, write: Write, target: str) -> None:
    write({"CLAUDE.md": f"# Here\n\n[x]({target})", "b.md": "# There"})
    message = f"the link to {target} {ANCHOR_ADVICE}"
    assert found(root, _findings.DEAD_ANCHOR) == [("CLAUDE.md", 3, message)]


@pytest.mark.parametrize(
    "target",
    [
        *("b.md#there", "b.md#There", "b.md#%C3%BCber-uns", "b.md#own", "b.md", "b.md#", "#here"),
        *("b.md#L10-20", "b.md#L10C5-L12C3", "b.md#user-content-there", "b.md#user-content-own"),
        *("b.md#markdown-header-there", "b.md#markdown-header-own", "b.md#readme", "b.md#_1"),
        *("b.md#fn1", "b.md#fnref1", "b.md#user-content-fn-1", "b.md#user-content-fnref-note-2"),
        *("b.md#anchor-2024", "b.md#readme-ov-file", "b.md#__tabbed_1_1"),
        *("b.md#contributing-ov-file", "b.md#MIT-1-ov-file", "b.md#lines-10", "b.md#lines-10:20"),
        *("b.md#L10,5", "b.md#L10,5-L12,3", "b.md#section", "b.md#section-1", "b.md#id1"),
        "b.md#-_1",
        *("b.md#L10", "b.md#L10-L20", "b.md#top", "b.md#:~:text=x", "b.md#<name>", "b.py#gone"),
        *(
            "absent.md#gone",
            "../b.md#gone",
            "docs.md#gone",
            "latin.md#gone",
            "https://x.org/b.md#y",
        ),
    ],
)
def test_an_anchor_that_is_not_certainly_dead_is_left_alone(
    root: Path, write: Write, target: str
) -> None:
    write({"b.md": '# There\n\n## Über uns\n\n<a id="own"></a>', "b.py": "", "docs.md/c": ""})
    write({"CLAUDE.md": f"# Here\n\n[x]({target})"})
    (root / "latin.md").write_bytes(b"# \xfcber")
    assert found(root, _findings.DEAD_ANCHOR) == []


@pytest.mark.parametrize(
    ("heading", "fragment"),
    [
        *(("v1.0", "v1-0"), ("v1.0", "v10"), ("A & B", "a--b"), ("A & B", "a-b")),
        *(("\u2705 Done", "\u2705-done"), ("\u2705 Done", "%E2%9C%85-done")),
        *(("\u2705 Done", "-done"), ("\u2705 Done", "done")),
        *(("U\u0308ber", "%C3%BCber"), ("\u00dcber", "u%CC%88ber")),
        *(("Installation", "\u2705"), ("Installation", "%E2%9C%85"), ("Installation", "-")),
        ("Installation", "user-content-%E2%9C%85"),
        *(("Caf\u00e9", "cafe"), ("Caf\u00e9", "caf%C3%A9"), ("2024", "anchor-2024")),
        *(("1. Setup", "setup"), ("1. Setup", "1-setup"), ("\u0141\u00f3d\u017a", "lodz")),
        ("\u039f\u0394\u039f\u03a3", "%CE%BF%CE%B4%CE%BF%CF%83"),
        ("Markdown header rules", "markdown-header-rules"),
        ("Markdown header rules", "markdown-header-markdown-header-rules"),
    ],
)
def test_the_spelling_of_any_host_is_accepted(
    root: Path, write: Write, heading: str, fragment: str
) -> None:
    write({"CLAUDE.md": f"[x](b.md#{fragment})", "b.md": f"# {heading}"})
    assert found(root, _findings.DEAD_ANCHOR) == []


def test_a_file_with_an_unclear_heading_is_not_judged(root: Path, write: Write) -> None:
    write({"b.md": "# Setup\n\n## Use <skill_name>", "c.md": "# Setup"})
    write({"CLAUDE.md": "[x](b.md#gone)\n\n[x](c.md#gone)"})
    message = f"the link to c.md#gone {ANCHOR_ADVICE}"
    assert found(root, _findings.DEAD_ANCHOR) == [("CLAUDE.md", 3, message)]


def test_the_options_of_a_directive_name_anchors(root: Path, write: Write) -> None:
    directives = "```{note}\n:name: one\n```\n```{math}\n:label: two\n```"
    write({"b.md": f"# Setup\n\n{directives}\n```{{note}}\n---\nname: three\n---\n```"})
    write({"c.md": "# Setup\n\n```{eval-rst}\n.. _label:\n```"})
    live = "[x](b.md#one) [x](b.md#two) [x](b.md#equation-two) [x](b.md#three) [x](c.md#label)"
    write({"CLAUDE.md": f"{live}\n\n[x](b.md#gone)"})
    message = f"the link to b.md#gone {ANCHOR_ADVICE}"
    assert found(root, _findings.DEAD_ANCHOR) == [("CLAUDE.md", 3, message)]


def test_a_part_of_a_heading_is_no_anchor(root: Path, write: Write) -> None:
    write({"CLAUDE.md": "[x](b.md#install)", "b.md": "# Installation"})
    message = f"the link to b.md#install {ANCHOR_ADVICE}"
    assert found(root, _findings.DEAD_ANCHOR) == [("CLAUDE.md", 1, message)]


def settings(command: str) -> str:
    hooks = {"Stop": [{"hooks": [{"command": command}]}]}
    return json.dumps({"env": {"KEY": SECRET}, "hooks": hooks}, indent=1)


def test_a_missing_hook_is_found(root: Path, write: Write) -> None:
    write({".claude/settings.json": settings(f"TOKEN={SECRET} python x/gone.py {SECRET}")})
    text = (root / ".claude/settings.json").read_text(encoding="utf-8")
    line = text[: text.index("gone.py")].count("\n") + 1
    message = (
        "hooks.Stop starts x/gone.py, which does not exist; add the script or remove the entry"
    )
    assert found(root, _findings.MISSING_HOOK) == [(".claude/settings.json", line, message)]


@pytest.mark.parametrize(
    "command",
    [
        *("python x/a.py", "[ -f x/gone.sh ] && sh x/gone.sh", "sh ../gone.sh", "sh $DIR/gone.sh"),
        *("sh x/gone.sh || python x/a.py", "./bin/tool run"),
    ],
)
def test_a_hook_that_is_not_certainly_missing_is_left_alone(
    root: Path, write: Write, command: str
) -> None:
    write({".claude/settings.json": settings(command), "x/a.py": ""})
    assert found(root, _findings.MISSING_HOOK) == []


@pytest.mark.parametrize(
    ("place", "target"),
    [(".claude/hooks", "../shared/hooks"), (".claude/hooks/a.sh", "../../shared/a.sh")],
)
def test_a_link_into_an_empty_directory_may_lead_into_a_submodule(
    root: Path, write: Write, link: Link, place: str, target: str
) -> None:
    write({".claude/settings.json": settings("bash .claude/hooks/a.sh")})
    (root / "shared").mkdir()
    link(place, target)
    assert found(root, _findings.MISSING_HOOK) == []
    write({"shared/README.md": ""})
    assert len(found(root, _findings.MISSING_HOOK)) == 1


@pytest.mark.parametrize("name", ["gone.py", "docs/gone.md", "b/c.md", "x/../gone.lock"])
def test_an_unmatched_name_is_found(root: Path, write: Write, name: str) -> None:
    write({"CLAUDE.md": f"a\n`{name}`", "docs/ab/c.md": ""})
    message = f"`{name}` matches no file; correct it if it should"
    assert found(root, _findings.UNMATCHED_NAME) == [("CLAUDE.md", 2, message)]


@pytest.mark.parametrize(
    "name",
    [
        *("c.md", "ab/c.md", "docs/ab/c.md", "./docs/ab/c.md", "d.md", "../ab/c.md", "docs"),
        *("node_modules/p/x.js", "*.md", "{a,b}.md", "[a].md", "<a>.md", "/etc/a.md", "~/a.md"),
        *("../../../a.md", "a.exe", "a b.md", "https://x.org/a.md", ("a" * 5000) + ".md"),
    ],
)
def test_a_name_that_may_be_right_is_left_alone(root: Path, write: Write, name: str) -> None:
    write({"docs/ab/c.md": "", "docs/x/d.md": "", "node_modules/p/x.js": ""})
    write({"CLAUDE.md": "@docs/x/e.md\n\n```\nabsent.md\n```\n\nabsent.md"})
    write({"docs/x/e.md": f"`{name}`"})
    assert found(root, _findings.UNMATCHED_NAME) == []


@pytest.mark.parametrize(
    ("text", "line", "message"),
    [
        ("`npm run gone`", 1, "`npm run gone` names no script of a package.json"),
        ("`npm run-script gone`", 1, "`npm run-script gone` names no script of a package.json"),
        ("```\n$ cd x && npm run gone\n```", 2, "`npm run gone` names no script of a package.json"),
        ("`make -s A=1 gone`", 1, "`make gone` names no target of a makefile"),
        ("```sh\nls; make gone | cat\n```", 2, "`make gone` names no target of a makefile"),
        ("`python gone.py --x`", 1, "`python gone.py` names no file"),
        ("`uv run python3 x/gone.py`", 1, "`python3 x/gone.py` names no file"),
    ],
)
def test_an_unknown_command_is_found(
    root: Path, write: Write, text: str, line: int, message: str
) -> None:
    write({"CLAUDE.md": text, "package.json": '{"scripts": {"a": ""}}', "sub/package.json": "[]"})
    write({"Makefile": "A := gone:\nB = gone: x\n# gone: x\na: gone\n\techo gone: x\n"})
    write({"sub/Makefile": "include-all: x\n\tinclude x.mk\n"})
    assert found(root, _findings.UNKNOWN_COMMAND) == [
        ("CLAUDE.md", line, f"{message}; {COMMAND_ADVICE}")
    ]


@pytest.mark.parametrize(
    "command",
    [
        *("npm run a", "npm run b:c", "npm run", "npm run <name>", "npm run -s x", "npm test"),
        *(
            "make a",
            "make b",
            "make c",
            "make d",
            "make e",
            "make f",
            "make -j 4 x",
            "make -C docs x",
            "make",
            "make $X",
        ),
        *("make sure that it runs", "make a gone"),
        *("make <target>", "python x/a.py", "python a.py", "python -m gone", "python <x>.py"),
        *("python /x/gone.py", "python ~/gone.py", "python ../gone.py", "echo make gone"),
    ],
)
def test_a_command_that_may_be_right_is_left_alone(root: Path, write: Write, command: str) -> None:
    write({"package.json": '{"scripts": {"a": ""}}', "w/package.json": '{"scripts": {"b:c": ""}}'})
    write({"Makefile": "a: x\n", "w/rules.mk": "b \\\n c &:\n", "x/a.py": ""})
    write({"w/GNUmakefile": "d e&: x\n", "x/makefile": "f:\n"})
    write({"CLAUDE.md": f"`{command}`\n\nmake gone\n\n```\n{command}\n```"})
    assert found(root, _findings.UNKNOWN_COMMAND) == []


@pytest.mark.parametrize(
    "makefile",
    [
        *("include x.mk", "-include x.mk", "sinclude x.mk", "  include x.mk", "include \\\n x.mk"),
        *("include\tx.mk", "-include\tx.mk", "sinclude\tx.mk", "%.o: %.c", "$(NAMES): x"),
        *(".DEFAULT:", "$(eval $(X))", "  ${eval $(X)}"),
    ],
)
def test_a_makefile_that_may_hold_more_targets_is_not_judged(
    root: Path, write: Write, makefile: str
) -> None:
    write({"CLAUDE.md": "`make gone`", "Makefile": f"a:\n\n{makefile}\n"})
    assert found(root, _findings.UNKNOWN_COMMAND) == []


@pytest.mark.parametrize("content", [b"{", b"\xff", b"[" * 100_000])
def test_a_file_that_cannot_be_read_is_not_judged(root: Path, write: Write, content: bytes) -> None:
    write({"CLAUDE.md": "`npm run gone`"})
    (root / "package.json").write_bytes(content)
    assert found(root, _findings.UNKNOWN_COMMAND) == []


def test_a_makefile_that_cannot_be_read_is_not_judged(root: Path, write: Write) -> None:
    write({"CLAUDE.md": "`make gone`"})
    (root / "Makefile").write_bytes(b"\xff")
    assert found(root, _findings.UNKNOWN_COMMAND) == []


@pytest.mark.parametrize("mention", ["", "my-style.md", "style.markdown", "style"])
def test_an_unrouted_file_is_found(root: Path, write: Write, mention: str) -> None:
    write({SKILL: mention, STYLE: "This is style.md."})
    message = "no other guidance file links to it or names it; link to it or remove it"
    assert found(root, _findings.UNROUTED_FILE) == [(STYLE, 1, message)]


@pytest.mark.parametrize(
    "mention",
    ["[x](references/style.md)", "Read style.md.", "`style.md`", "参照style.md文件", "_style.md_"],
)
def test_a_routed_file_is_left_alone(root: Path, write: Write, mention: str) -> None:
    write({STYLE: "", ".claude/rules/r.md": mention, SKILL: "", ".claude/skills/t/SKILL.md": ""})
    assert found(root, _findings.UNROUTED_FILE) == []


@pytest.mark.parametrize("name", ["my style.md", "déjà-vu.md"])
def test_a_file_with_an_unusual_name_can_be_routed(root: Path, write: Write, name: str) -> None:
    path = f".claude/skills/s/{name}"
    write({SKILL: "", path: ""})
    assert [place for place, _, _ in found(root, _findings.UNROUTED_FILE)] == [path]
    write({SKILL: f"[x](<{name}>)"})
    assert found(root, _findings.UNROUTED_FILE) == []


def test_a_repeated_rule_is_found_once_at_its_first_place(root: Path, write: Write) -> None:
    write({"CLAUDE.md": "- short\n- one **two** three four five six.\n- short"})
    write({"x/CLAUDE.md": "one two three\nfour five six"})
    message = "the same text in 1 other place, first x/CLAUDE.md:1; keep one and point to it"
    assert found(root, _findings.REPEATED_RULE) == [("CLAUDE.md", 2, message)]
    write({"y/CLAUDE.md": "# H\n\n* one two three four five six;"})
    message = "the same text in 2 other places, first x/CLAUDE.md:1; keep one and point to it"
    assert found(root, _findings.REPEATED_RULE) == [("CLAUDE.md", 2, message)]


@pytest.mark.parametrize("other", ["One two three four five six", "one two three four five"])
def test_a_rule_that_is_not_repeated_is_left_alone(root: Path, write: Write, other: str) -> None:
    write({"CLAUDE.md": f"- one two three four five six\n- {other}\n- one two three four five"})
    assert found(root, _findings.REPEATED_RULE) == []


def test_an_agents_md_that_is_not_loaded_is_found(root: Path, write: Write) -> None:
    write({"AGENTS.md": "[x](absent.md)"})
    assert found(root, _findings.NOT_LOADED) == []
    write({"CLAUDE.md": ""})
    message = (
        "Claude Code reads the CLAUDE.md that applies here instead;"
        " import this file there, with @ and the path from there, or remove it"
    )
    assert [(f.path, f.line, f.message) for f in survey(load_setup(root))] == [
        ("AGENTS.md", 1, message)
    ]
    write({"CLAUDE.md": "@AGENTS.md"})
    assert found(root, _findings.NOT_LOADED) == []


def test_findings_are_sorted_and_reported_once(root: Path, write: Write) -> None:
    write(
        {"b/CLAUDE.md": "[x](z.md)", "a/CLAUDE.md": "`z.md` [x](z.md) `y.md`\n[x](y.md) [x](y.md)"}
    )
    assert [(f.path, f.line, f.kind, f.severity) for f in survey(load_setup(root))] == [
        ("a/CLAUDE.md", 1, "dead-link", "error"),
        ("a/CLAUDE.md", 1, "unmatched-name", "note"),
        ("a/CLAUDE.md", 1, "unmatched-name", "note"),
        ("a/CLAUDE.md", 2, "dead-link", "error"),
        ("b/CLAUDE.md", 1, "dead-link", "error"),
    ]


def test_a_long_name_is_cut_in_every_message(root: Path, write: Write) -> None:
    long = "a" * 150
    cut = "a" * 99 + "…"
    rule = "one two three four five six"
    write({"CLAUDE.md": f"# H\n\n[x]({long}) [x](#{long})\n@{long}.md\n`{long}.md`\n\n- {rule}"})
    write({".claude/rules/r.md": f"`npm run {long}` `make {long}` `python {long}.py`"})
    write({"package.json": "{}", "Makefile": "", f"x/{long}/CLAUDE.md": rule})
    write({".claude/settings.json": settings(f"sh x/{long}.sh").replace("Stop", long)})
    messages = [f.message for f in survey(load_setup(root))]
    assert len(messages) == 9
    assert not [message for message in messages if long[:100] in message]
    assert f"the link to {cut} {LINK_ADVICE}" in messages
    assert f"`make {cut}` names no target of a makefile; {COMMAND_ADVICE}" in messages


def test_no_secret_of_the_settings_is_repeated(root: Path, write: Write) -> None:
    write({".claude/settings.json": settings(f"API_KEY={SECRET} sh x/gone.sh --key {SECRET}")})
    write({".mcp.json": json.dumps({"mcpServers": {"a": {"env": {"KEY": SECRET}}}})})
    write({"CLAUDE.md": "[x](.mcp.json) [y](.claude/settings.json#a) `.mcp.json`"})
    setup = load_setup(root)
    findings = survey(setup)
    assert [f.kind for f in findings] == [_findings.MISSING_HOOK]
    assert SECRET not in repr(setup) + repr(findings)


def test_no_message_repeats_a_part_of_a_secret(root: Path, write: Write) -> None:
    # Each name is cut in the middle of the token, and half a token is no longer recognised.
    name = f"{'a' * 79}/sk-{'hunter2' * 5}"
    rule = "one two three four five six"
    write({"CLAUDE.md": f"# H\n\n[x]({name}) [x](#{name})\n@{name}.md\n`{name}.md`\n\n- {rule}"})
    write({".claude/rules/r.md": f"`npm run {name}` `make {name}` `python {name}.py`"})
    write({"package.json": "{}", "Makefile": "", f"x/{name}/CLAUDE.md": rule})
    write({".claude/settings.json": settings(f"sh x/{name}.sh").replace("Stop", name)})
    messages = [f.message for f in survey(load_setup(root))]
    assert len(messages) == 9
    assert not [message for message in messages if "hunter2" in message]


def test_the_survey_changes_nothing(root: Path, write: Write) -> None:
    write({"CLAUDE.md": "[x](b.md#y) `sh x/a.sh` `make a`", "b.md": "", "x/a.sh": "touch c.md"})
    write({".claude/settings.json": settings("sh x/a.sh")})

    def state() -> dict[Path, tuple[int, bytes]]:
        files = [path for path in root.rglob("*") if path.is_file()]
        return {path: (path.stat().st_mtime_ns, path.read_bytes()) for path in files}

    before = state()
    survey(load_setup(root))
    assert state() == before


def test_a_file_that_has_gone_since_is_an_error(root: Path, write: Write) -> None:
    write({"CLAUDE.md": "a"})
    setup = load_setup(root)
    (root / "CLAUDE.md").unlink()
    with pytest.raises(_errors.SetupError, match=r"CLAUDE\.md cannot be read"):
        survey(setup)


def test_many_names_and_many_files_take_linear_time(
    root: Path, write: Write, check_linear: Callable[..., None]
) -> None:
    def setup(count: int) -> Setup:
        folder = str(count)
        write({f"{folder}/.claude/skills/s/{n}.md": f"`gone{n}.md` rule {n}" for n in range(count)})
        names = " ".join(f"`x/{n}.md` [x]({n}.md) `make t{n}`" for n in range(count))
        targets = "".join(f"t{n}:\n" for n in range(count))
        write({f"{folder}/CLAUDE.md": names, f"{folder}/Makefile": targets})
        return load_setup(root / folder)

    def check(setup: Setup) -> None:
        assert len(survey(setup)) == 3 * int(setup.root.name)

    check_linear(check, setup, 3_000)


@pytest.mark.parametrize(
    "text",
    [
        lambda n: "[x](" + "a/" * n + "b.md)",
        lambda n: "@" + "a/" * n + "b.md",
        lambda n: "[x](#user-content-" + "l1-" * (n // 2) + ")\n\n# " + "l1-" * (n // 2),
        lambda n: "@./" + "a\\ " * n + "é",
        lambda n: "`" + "a/" * n + "b.md`",
        lambda n: "`" + ".md" * n + "!`",
        lambda n: "`python " + "a." * n + "!.py`",
        lambda n: "```\n" + "make x;" * (n // 2) + "\n```",
    ],
    ids=["link", "import", "anchor", "escapes", "path", "suffixes", "script", "make"],
)
def test_a_hostile_target_takes_linear_time(
    root: Path, write: Write, check_linear: Callable[..., None], text: Callable[[int], str]
) -> None:
    def setup(size: int) -> Setup:
        write({"CLAUDE.md": text(size), "Makefile": "x:"})
        return load_setup(root)

    def check(setup: Setup) -> None:
        assert survey(setup) == ()

    check_linear(check, setup, 200_000)
