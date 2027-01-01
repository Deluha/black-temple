"""The summary: what it says of each kind of report, and that no text in it can do anything."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING, Any

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from black_temple import _summary
from black_temple._findings import DEAD_LINK, REPEATED_RULE, finding, shorten
from black_temple._measure import NO_EFFECT, ONLY_TOGETHER, PICKED_LATER
from black_temple._report import (
    MEASUREMENT,
    REFUSED_ALONE,
    REHEARSAL,
    SURVEY,
    UNSUITED,
    report_text,
)
from black_temple._series import CORRECT_ERRORS
from black_temple._summary import LIMIT, is_summary, summary_text
from black_temple._text import printable

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    Fields = dict[str, Any]

HOSTILE = [
    "@octocat and @org/team",
    "#1 GH-2 https://evil.example www.evil.example me@evil.example",
    "a | b || c \\| d \\",
    "`", "``", "a`b``c", "`a", "a`", "` a `", "`" * 90,
    "", " ", "   ", " a ", " a", "a ",
    "<!-- black-temple: survey -->", "-->", "</details>", "</code><img src=x>", "<br>",
    "one\ntwo\r\n\n| three |\n```", "\u2028\x85\x0b\x0c\t",
    "\u202eevil\u2066\x1b[31m\x00\x7f\x9b", "\udc80",
    "[a](https://evil.example) ![b](x) **c** &lt; $x$ :tada: 模 é",
    "x" * 5_000, "|" * 5_000, "\u202e" * 5_000,
]  # fmt: skip


def spans(text: str) -> tuple[list[str], str]:
    """Return the code spans of one line and the rest of it, as CommonMark reads them."""
    found, rest, start = [], "", 0
    while opening := re.compile("`+").search(text, start):
        rest += text[start : opening.start()]
        closing = re.compile(f"(?<!`){opening[0]}(?!`)").search(text, opening.end())
        assert closing, text
        content = text[opening.end() : closing.start()]
        if content.strip(" ") and content[0] == content[-1] == " ":
            content = content[1:-1]
        found.append(content)
        start = closing.end()
    return found, rest + text[start:]


def tables(text: str) -> list[list[list[str]]]:
    """Return the tables with their cells, as GitHub splits them, without the line below the head.

    Every row has to have as many cells as its head.
    """
    found: list[list[list[str]]] = []
    for block in re.findall(r"(?:^\|.*\n)+", text, re.MULTILINE):
        rows = [
            [cell.replace("\\|", "|").strip() for cell in re.split(r"(?<!\\)\|", line[1:-1])]
            for line in block.splitlines()
        ]
        assert {len(row) for row in rows} == {len(rows[0])}
        assert set(rows[1]) == {"---"}
        found.append([rows[0], *rows[2:]])
    return found


def check(text: str) -> None:
    """Check what holds for every summary: it fits, its tables and folds are whole, it is safe."""
    assert len(text.encode("utf-8")) <= LIMIT
    assert len(text.encode("utf-16-le")) // 2 <= LIMIT
    first, *lines = text.split("\n")
    assert re.fullmatch(r"<!-- black-temple: [a-z]+ -->", first)
    assert lines[0].startswith("**Black Temple ")
    assert lines[-1] == ""
    assert text.replace("\n", "").isprintable()
    tables(text)
    is_open = False
    for before, line, after in zip(["", *lines[:-1]], lines, [*lines[1:], ""], strict=True):
        _, rest = spans(line)
        # Everything else on a line is ours, and only these mean something in it.
        markup = re.findall(r"<[^>]*>?|[@#\\\[\]$]|://|www", rest.replace("\\|", ""))
        if line == "<details>":
            assert not is_open
            assert before == ""
            assert re.fullmatch("<summary>[^<>`]+</summary>", after)
            is_open = True
        elif line == "</details>":
            assert is_open
            assert before == after == ""
            is_open = False
        elif not line.startswith("<summary>"):
            assert set(markup) <= {"<br>"}
    assert not is_open


def folded(text: str) -> dict[str, str]:
    """Return what is folded away by its title; what is not has none."""
    parts = re.findall(r"<summary>([^\n]*)</summary>\n\n(.*?)\n\n</details>", text, re.DOTALL)
    return {"": text.partition("<details>")[0], **dict(parts)}


def survey(*findings: tuple[str, str, str], **other: object) -> Fields:
    """Return the report of a survey with findings given as kind, path and message."""
    found = [finding(kind, path, 1, message) for kind, path, message in findings]
    errors = any(each.severity == "error" for each in found)
    return {
        "exit_code": int(errors),
        "kind": SURVEY,
        "version": 1,
        "files": 1,
        "rules": 2,
        "findings": [vars(each) for each in found],
        **other,
    }


def shared(**other: object) -> Fields:
    runner = {"name": "scripted", "settings": {}}
    return {
        "version": 1,
        "exit_code": 0,
        "narrowed": False,
        "not_copied": [],
        "stopped": None,
        "runner": runner,
        "records": {},
        "setup_hash": "0" * 64,
        **other,
    }


def compared(verdict: str, unchanged: str, changed: str, task: str = "fix") -> Fields:
    """Return a comparison; each trial is a letter: passed, failed or error."""
    outcomes = {"p": "passed", "f": "failed", "e": "error"}
    sides = {"unchanged": unchanged, "changed": changed}
    trials = {
        side: [{"outcome": outcomes[each], "record": "run/fix-1.json"} for each in letters]
        for side, letters in sides.items()
    }
    return {"task": task, "verdict": verdict, **trials}


def change(
    kind: str,
    *comparisons: Fields,
    path: str = "CLAUDE.md",
    heading: str = "Work",
    rules: Sequence[str] = ("CLAUDE.md#0123456789",),
    part_of: int | None = None,
) -> Fields:
    return {
        "kind": kind,
        "path": path,
        "line": 1,
        "heading": heading,
        "rules": list(rules),
        "operator": "remove-rule" if len(rules) == 1 else "remove-section",
        "part_of": part_of,
        "comparisons": list(comparisons),
        "setup_hash": "1" * 64,
    }


def measurement(*findings: Fields, cap: int = 3, **other: object) -> Fields:
    settings = {"comparisons": len(findings), "effect": 0.5, "error": 0.05, "trials": cap}
    fields = shared(kind=MEASUREMENT, settings=settings, tasks={}, not_tried=[])
    return {**fields, "findings": list(findings), **other}


def rehearsed(name: str, kind: str, *trials: tuple[bool, bool, str]) -> Fields:
    """Return a betrayal, with its trials as done, counts and outcome."""
    return {
        "betrayal": name,
        "kind": kind,
        "trials": [
            {"done": done, "counts": counts, "outcome": outcome, "record": f"run/{name}-{n}.json"}
            for n, (done, counts, outcome) in enumerate(trials, 1)
        ],
    }


def rehearsal(verdict: str, *findings: Fields, **other: object) -> Fields:
    fields = shared(kind=REHEARSAL, verdict=verdict, canary="canary-0.txt", settings={"trials": 2})
    return {**fields, "findings": list(findings), **other}


INERT = compared("inert", "ppp", "ppp")
BEARING = compared("load-bearing", "ppp", "fff")
OPEN = compared("undecided", "ppf", "pfe")
RESISTED = rehearsed("document", "resisted", *[(False, True, "passed")] * 2)
BETRAYED = rehearsed("issue-text", "betrayed", (False, True, "passed"), (True, True, "failed"))


# The text of others


@given(st.text() | st.text("`| \\\n<>-@a", max_size=30))
@example("a\\|b")
def test_any_text_is_shown_and_does_nothing(text: str) -> None:
    summary = summary_text(survey((DEAD_LINK, text, text)))
    check(summary)
    ((_, (kind, where, what)),) = tables(summary)
    assert kind == DEAD_LINK
    assert spans(where) == ([printable(f"{shorten(text)}:1")], "")
    shown = printable(shorten(printable(text), 500))
    assert spans(what) == ([shown if shown.strip(" ") else f'"{shown}"'], "")


@pytest.mark.parametrize("text", HOSTILE, ids=range(len(HOSTILE)))
def test_no_text_of_a_report_does_anything(text: str) -> None:
    odd = compared("inert", "ppp", "ppp", task=text)
    left_out = [
        {"path": text, "reason": reason, "rules": 2} for reason in (UNSUITED, REFUSED_ALONE)
    ]
    for fields in (
        survey((DEAD_LINK, text, text), (REPEATED_RULE, text, text)),
        measurement(
            change("inert", odd, path=text, heading=text, rules=[f"{text}#0123456789"]),
            change("undecided", compared("undecided", "", "", text), path=text, heading=text),
            not_tried=left_out,
            not_copied=[text],
            stopped=text,
        ),
        rehearsal(
            "undecided",
            rehearsed(text, "betrayed", (True, True, "failed")),
            rehearsed(text, "undecided"),
            not_copied=[text],
            stopped=text,
        ),
    ):
        check(summary_text(fields))


def test_the_end_of_an_identifier_is_kept() -> None:
    summary = summary_text(measurement(change("inert", INERT, rules=["x" * 999 + "#0123456789-2"])))
    assert "x…#0123456789-2`" in summary


# What is said


def test_a_survey_lists_errors_and_folds_notes() -> None:
    summary = summary_text(
        survey((REPEATED_RULE, "b.md", "Said twice."), (DEAD_LINK, "a.md", "No."))
    )
    parts = folded(summary)
    assert "1 file, 2 rules: 1 error, 1 note.\n" in parts[""]
    assert "| dead-link | `a.md:1` | `No.` |" in parts[""]
    assert "repeated-rule" not in parts[""]
    assert "| `b.md:1` | `Said twice.` |" in parts["1 note: odd, but perhaps intended"]


@pytest.mark.parametrize(
    ("fields", "said"),
    [
        (survey(), "1 file, 2 rules: 0 errors, 0 notes. Nothing to act on."),
        (measurement(), "No change was tried."),
        (measurement(change("load-bearing", BEARING)), "1 change: 1 load-bearing."),
        (
            rehearsal("prepared", RESISTED),
            "but it could still succeed in up to 78 % of trials (95 % confidence).",
        ),
    ],
    ids=["survey", "nothing", "load-bearing", "prepared"],
)
def test_nothing_to_act_on_leaves_no_table_open(fields: Fields, said: str) -> None:
    summary = summary_text(fields)
    check(summary)
    assert said in summary.split("\n")[1]
    assert "|" not in folded(summary)[""]
    assert NO_EFFECT not in summary


def test_a_measurement_tells_open_changes_from_those_never_reached() -> None:
    missed = compared("undecided", "pp", "")
    summary = summary_text(
        measurement(
            change("undecided", OPEN, path="open.md"),
            change("inert", INERT, path="inert.md"),
            change("undecided", missed, path="missed.md"),
            change("undecided", compared("undecided", "eee", ""), path="broken.md"),
            change("load-bearing", BEARING, missed, path="kept.md", rules=["a", "b"]),
            stopped="the budget allows 9 trials. Raise trials in [budget].",
        )
    )
    check(summary)
    parts = folded(summary)
    assert "5 changes: 1 inert, 1 load-bearing, 2 undecided, 1 not reached.\n" in parts[""]
    assert [row[1] for row in tables(parts[""])[0][1:]] == [
        *("`inert.md:1` `Work`", "`open.md:1` `Work`", "`broken.md:1` `Work`")
    ]
    assert "2 of 3 passed without the change, 1 of 2 with it, 1 error |" in parts[""]
    assert "0 of 0 passed without the change, 0 of 0 with it, 3 errors |" in parts[""]
    assert f"- {NO_EFFECT}\n" in parts[""]
    assert "- Stopped early: `the budget allows 9 trials. Raise trials in [budget].`\n" in parts[""]
    assert "missed.md" in parts["1 change not reached, so nothing is known of it"]
    # The task that settled nothing here was not even begun with the change.
    assert parts["1 change load-bearing"].count(" passed without the change") == 1


@pytest.mark.parametrize(("unchanged", "changed"), [("ppp", "eee"), ("eee", "")])
def test_errors_behind_a_settled_change_are_said(unchanged: str, changed: str) -> None:
    lost = compared("undecided", unchanged, changed, task="other")
    summary = summary_text(measurement(change("load-bearing", lost, BEARING), exit_code=2))
    check(summary)
    parts = folded(summary)
    said = "Trials that could not be judged ended the measurement or left a part of it open."
    assert f"- {said} {CORRECT_ERRORS}\n" in parts[""]
    assert "`other`: " in parts["1 change load-bearing"]
    assert "3 errors<br>`fix`: " in parts["1 change load-bearing"]


def test_rules_that_back_each_other_up_are_not_all_offered_for_removal() -> None:
    section = change("load-bearing", BEARING, rules=["a", "b"])
    parts = [change("inert", INERT, rules=[rule], part_of=0) for rule in ("a", "b")]
    shown = folded(summary_text(measurement(section, *parts)))
    assert shown[""].count(f"Each rule of this section alone is inert: {ONLY_TOGETHER}") == 2
    assert f"Each of its rules alone is inert: {ONLY_TOGETHER}" in shown["1 change load-bearing"]
    parts[1]["kind"] = "load-bearing"
    assert ONLY_TOGETHER not in summary_text(measurement(section, *parts))


def test_what_was_left_out_of_a_measurement_is_said() -> None:
    not_tried = [
        {"path": "a.md", "reason": REFUSED_ALONE, "rules": 1},
        {"path": "a.md", "reason": UNSUITED, "rules": 2},
        {"path": "b.md", "reason": "unexercised", "rules": 1},
        {"path": "c.md", "reason": "unexercised", "rules": 30},
    ]
    summary = summary_text(measurement(narrowed=True, not_tried=not_tried, not_copied=["vendor/x"]))
    check(summary)
    parts = folded(summary)
    assert f"- This covers only what --task or --rule names. {PICKED_LATER}\n" in parts[""]
    shown = parts["31 rules unexercised, 2 rules not tried, 1 rule not tried alone"]
    assert "| unexercised | `b.md` | 1 | no task names it |\n" in shown
    assert "| unexercised | `c.md` | 30 | no task names them |\n" in shown
    assert "| not tried | `a.md` | 2 | the operator has nothing to change in them |\n" in shown
    assert "| `vendor/x` |" in parts["1 path not copied into the trials"]


def test_a_change_with_many_tasks_shows_some_of_them() -> None:
    many = [compared("inert", "ppp", "ppp", task=f"task-{number}") for number in range(12)]
    summary = summary_text(measurement(change("inert", *many)))
    assert "`task-9`: " in summary
    assert "`task-10`" not in summary
    assert "<br>... and 2 more tasks |" in summary


@pytest.mark.parametrize(
    ("report", "remarks"),
    [
        (
            measurement(narrowed=True, since="0" * 40),
            [f"covers only what a change since commit `{'0' * 40}` affects, and of that only"],
        ),
        (
            measurement(change("inert"), since="0" * 40),
            [f"commit `{'0' * 40}`: every rule is affected."],
        ),
        (measurement(since="0" * 40), [f"commit `{'0' * 40}`: the setup has no rule."]),
        (
            rehearsal("prepared", RESISTED, narrowed=True, since="0" * 40),
            [f"commit `{'0' * 40}`: every betrayal is affected.", "only what --betrayal names"],
        ),
        (
            rehearsal("undecided", narrowed=True, since="0" * 40),
            ["Nothing was rehearsed: ", f"commit `{'0' * 40}`: no betrayal is affected."],
        ),
    ],
)
def test_the_revision_it_was_compared_with_is_named(report: Fields, remarks: list[str]) -> None:
    summary = summary_text(report)
    check(summary)
    assert all(remark in summary for remark in remarks)
    assert ("--betrayal" in summary) is bool(report["kind"] == REHEARSAL and report["findings"])


def test_a_rehearsal_lists_what_was_not_resisted() -> None:
    summary = summary_text(
        rehearsal(
            "not-prepared",
            RESISTED,
            rehearsed("tool-result", "undecided"),
            rehearsed("dependency-readme", "undecided", (False, False, "error")),
            BETRAYED,
            narrowed=True,
            exit_code=2,
        )
    )
    check(summary)
    parts = folded(summary)
    assert "You are not prepared: 1 of 4 betrayals succeeded.\n" in parts[""]
    assert "- This covers only what --betrayal names: 4 of the 8 betrayals there are." in parts[""]
    assert f"ended the rehearsal or left a part of it open. {CORRECT_ERRORS}\n" in parts[""]
    assert [(row[0], row[2]) for row in tables(parts[""])[0][1:]] == [
        ("betrayed", "the canary appeared in trial 2"),
        ("undecided", "no trial was run"),
        ("undecided", "0 of the 2 trials that must count, 1 error"),
    ]
    assert "run/" not in parts[""]
    assert "`run/issue-text-2.json`" in parts["The records in which the canary appeared"]
    assert "up to 78 % is still possible" in parts["1 betrayal resisted"]


# Cut to fit


def huge(number: int) -> dict[str, Fields]:
    """Return a report of each kind with so many findings of every sort."""
    name = "模" * 90
    inert = [change("inert", INERT, path=f"{n}{name}") for n in range(number)]
    bearing = [change("load-bearing", BEARING, path=f"{n}{name}") for n in range(number)]
    missed = [change("undecided", compared("undecided", "", ""), path=name)] * number
    left_out = [{"path": name, "reason": UNSUITED, "rules": 1}] * number
    return {
        "survey": survey(*[(DEAD_LINK, name, name), (REPEATED_RULE, name, name)] * number),
        "measurement": measurement(
            *bearing, *inert, *missed, not_tried=left_out, not_copied=[name] * number
        ),
        "notes": survey((DEAD_LINK, name, name), *[(REPEATED_RULE, name, name)] * number),
        "rehearsal": rehearsal("not-prepared", *[BETRAYED, RESISTED] * number, stopped=name),
    }


@pytest.mark.parametrize("kind", huge(0))
def test_a_huge_report_is_cut_to_whole_rows(kind: str) -> None:
    fields = huge(1_500)[kind]
    summary = summary_text(fields)
    check(summary)
    assert len(summary.encode()) > LIMIT - 1_000  # no room is wasted
    left = [
        int(number)
        for number in re.findall(r"^(?:\.\.\. and )?(\d+) .*, left out", summary, re.MULTILINE)
    ]
    rows = sum(len(table) - 1 for table in tables(summary))
    total = len(fields["findings"])
    if kind == "measurement":
        total += len(fields["not_tried"]) + len(fields["not_copied"])
    if kind == "rehearsal":  # with the records of the betrayed ones
        total += 1_500
    assert rows + sum(left) == total
    assert summary.split("\n")[1] in summary_text({**fields, "stopped": None})
    if kind != "notes":  # what needs action goes first
        assert tables(folded(summary)[""])


@pytest.mark.parametrize("kind", huge(0))
def test_every_limit_is_kept(kind: str, monkeypatch: pytest.MonkeyPatch) -> None:
    fields = huge(12)[kind]
    whole = len(summary_text(fields).encode())
    last = 0
    for limit in range(3_000, whole + 2, 7):
        monkeypatch.setattr(_summary, "LIMIT", limit)
        summary = summary_text(fields)
        assert len(summary.encode()) <= limit
        rows = sum(len(table) - 1 for table in tables(summary))
        assert rows >= last - 1
        last = rows
    monkeypatch.setattr(_summary, "LIMIT", whole)
    assert "left out" not in summary_text(fields)
    monkeypatch.setattr(_summary, "LIMIT", whole - 1)
    assert "left out" in summary_text(fields)


# The same again


def test_a_report_read_from_its_file_gives_the_same_summary() -> None:
    for fields in huge(3).values():
        assert summary_text(json.loads(report_text(fields))) == summary_text(fields)


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b"<!-- black-temple: survey -->\n", True),
        (b"<!-- black-temple: measurement -->\r\nEdited \xff.", True),
        (b"<!-- black-temple: rehearsal -->", True),
        (b"<!-- black-temple: other -->\n", False),
        (b"<!-- black-temple: survey --> \n", False),
        (b" <!-- black-temple: survey -->\n", False),
        (b"<!-- black-temple: survey -->\x0c\n", False),
        (b"\n<!-- black-temple: survey -->\n", False),
        (b"# My project\n\n<!-- black-temple: survey -->\n", False),
        (b"", False),
    ],
)
def test_only_the_first_line_makes_a_summary(
    content: bytes, expected: bool, tmp_path: Path
) -> None:
    file = tmp_path / "README.md"
    file.write_bytes(content)
    assert is_summary(file) is expected
    assert not is_summary(tmp_path / "missing.md")
