"""``black-temple measure``: the plan, the findings, and what is said of a measurement's end."""

from __future__ import annotations

import hashlib
import re
import sys
import tempfile
from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from black_temple import _measure
from black_temple.__main__ import main
from black_temple._commands import measure
from black_temple._exit_codes import ExitCode
from black_temple._mutate.registry import OPERATORS
from black_temple._runner.contract import Failure, Reason, Session
from black_temple._runner.scripted import ScriptedRunner
from black_temple._setup.rules import split

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from black_temple._runner.contract import Request

    Write = Callable[[dict[str, str]], None]
    Capture = pytest.CaptureFixture[str]

SETUP = """\
# Style
- Be brief.
- Be kind.

# Work
- Add tests.
- Never push.
"""
BRIEF, KIND, TESTS, PUSH = (rule.id for rule in split("CLAUDE.md", SETUP))

# A trial passes exactly when the copy still has the rule that the judge looks for.
FILE = """\
version = 1

[runner]
name = "scripted"

[[runner.session]]
task = "fix"
steps = [{ say = "done" }]
cost = 0.01

[budget]
trials = 300
minutes = 9

[measure]
trials = 20
effect = 1.0
error = 0.5

[[task]]
name = "fix"
prompt = "Go."
judges = [{ kind = "file-contains", path = "CLAUDE.md", text = "Add tests." }]
"""
BROKEN = FILE.replace("cost = 0.01", 'error = "It broke."')
SECOND_TASK = """
[[runner.session]]
task = "docs"
steps = [{ say = "done" }]

[[task]]
name = "docs"
prompt = "Write."
rules = ["docs/"]
judges = [{ kind = "file-absent", path = "x" }]
"""

PLAN = """\
fix: 2 comparisons, then up to 4 more of single rules
Each ends as soon as it is settled, after at most 20 trials without the change and 20 with it.
At most 140 trials, 9 minutes.
Runner: scripted.
"""
CAVEAT = "Inert means that no effect was found on these tasks, never that a rule is useless.\n"


@pytest.fixture(autouse=True)
def temporary(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path_factory.mktemp("copies")
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    return folder


@pytest.fixture(autouse=True)
def _in_the_setup(root: Path, write: Write, monkeypatch: pytest.MonkeyPatch) -> None:
    write({"CLAUDE.md": SETUP, "black-temple.toml": FILE})
    monkeypatch.chdir(root)


def output(capsys: Capture) -> str:
    """Return what was printed, with the times, the folder and the hash made the same."""
    text = re.sub(r"\d+\.\d s", "0.0 s", capsys.readouterr().out)
    text = re.sub(r"^(Manifest hash: )[0-9a-f]{64}$", r"\1known", text, flags=re.MULTILINE)
    return re.sub(r"(Records: ).*", r"\1here", text)


def findings(text: str) -> str:
    """Return what follows the empty line after the plan and the trials."""
    return text.partition("\n\n")[2]


def test_the_whole_output(root: Path, write: Write, capsys: Capture) -> None:
    write({"docs/CLAUDE.md": "- One.\n- Two.\n"})
    assert main(["measure"]) == ExitCode.FINDINGS
    text = output(capsys)
    assert text.startswith(
        f"{PLAN}passed  fix unchanged 1  0.0 s  $0.01\n"
        "passed  fix CLAUDE.md:1 remove-section 1  0.0 s  $0.01\n"
    )
    assert (
        "failed  fix CLAUDE.md:6 remove-rule 1  0.0 s  $0.01\n"
        "  file-contains: CLAUDE.md does not contain the text\n"
    ) in text
    shown = re.sub(r"\d+ of \d+ passed(.*), (\d+) of \d+ with", r"N passed\1, \2 with", text)
    shown = re.sub(r"Cost: \$\d\.\d\d", "Cost: some", re.sub(r", [1-9]\d* with", ", N with", shown))
    assert findings(shown) == (
        f"""\
inert         CLAUDE.md:1  "Style"  remove-section, 2 rules
  fix: N passed without the change, N with it
inert         CLAUDE.md:7  "Work"  remove-rule, {PUSH}
  fix: N passed without the change, N with it
load-bearing  CLAUDE.md:5  "Work"  remove-section, 2 rules
  fix: N passed without the change, 0 with it
load-bearing  CLAUDE.md:6  "Work"  remove-rule, {TESTS}
  fix: N passed without the change, 0 with it
unexercised   docs/CLAUDE.md  2 rules: no task names them
{CAVEAT}Cost: some.
Records: here
Manifest hash: known
"""
    )
    assert (root / "CLAUDE.md").read_text(encoding="utf-8") == SETUP


def test_the_hash_that_is_shown_is_that_of_the_manifest(root: Path, capsys: Capture) -> None:
    assert main(["measure"]) == ExitCode.FINDINGS
    (manifest,) = root.glob(".black-temple/records/*/manifest.json")
    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert f"Records: {manifest.parent}\nManifest hash: {digest}\n" in capsys.readouterr().out


@pytest.mark.parametrize("flag", ["-q", "--quiet"])
def test_quiet_keeps_the_plan_and_the_findings(capsys: Capture, flag: str) -> None:
    main(["measure"])
    whole = findings(output(capsys))
    assert main(["measure", "--fresh", flag]) == ExitCode.FINDINGS
    text = output(capsys)
    assert text == f"{PLAN}\n{whole[: whole.index('Cost: ')]}"


def test_quiet_keeps_a_trial_that_ended_in_an_error(write: Write, capsys: Capture) -> None:
    write({"black-temple.toml": BROKEN})
    assert main(["measure", "--quiet"]) == ExitCode.ERROR
    text = output(capsys)
    assert "error   fix unchanged 1  0.0 s\n  harness-error: It broke.\n" in text
    assert "3 errors\n    Errors ended the measurement first. Correct them and run again.\n" in text
    assert text.splitlines()[-1].startswith("Stopped after 3 of at most 140 trials: ")


def test_a_dry_run_prints_the_plan_and_makes_nothing(
    root: Path, temporary: Path, capsys: Capture
) -> None:
    assert main(["measure", "--dry-run", str(root / "black-temple.toml")]) == ExitCode.NOTHING
    assert output(capsys) == PLAN
    assert sorted(path.name for path in root.iterdir()) == ["CLAUDE.md", "black-temple.toml"]
    assert list(temporary.iterdir()) == []


def test_the_plan_comes_before_the_first_trial(
    capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    before = []

    def run(_: ScriptedRunner, _request: Request) -> None:
        before.append(capsys.readouterr().out)
        raise KeyboardInterrupt

    monkeypatch.setattr(ScriptedRunner, "run", run)
    with pytest.raises(KeyboardInterrupt):
        main(["measure", "--quiet"])
    assert before == [PLAN]
    assert "interrupted after 0 of at most 140 trials." in capsys.readouterr().err


def test_what_is_not_copied_is_said_also_when_quiet(write: Write, capsys: Capture) -> None:
    write({"env/pyvenv.cfg": ""})
    main(["measure", "--quiet"])
    assert output(capsys).startswith(f"{PLAN}Not copied: env. ")


def test_a_terminal_gets_the_banner_unless_quiet(
    capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    main(["measure", "--dry-run"])
    assert capsys.readouterr().out == f"Illidan Stormrage: spectral sight\n{PLAN}"
    main(["measure", "--dry-run", "--quiet"])
    assert capsys.readouterr().out == PLAN


# What to measure


def test_the_plan_names_a_task_with_nothing_to_measure(write: Write, capsys: Capture) -> None:
    write({"docs/CLAUDE.md": "- One.\n", "black-temple.toml": FILE + SECOND_TASK})
    assert main(["measure", "--dry-run", "--rule", "docs/"]) == ExitCode.NOTHING
    assert output(capsys).startswith(
        "fix: nothing to measure, because it exercises none of the rules that --rule names.\n"
        "docs: 1 comparison\n"
    )
    assert main(["measure", "--dry-run", "--task", "docs"]) == ExitCode.NOTHING
    assert output(capsys).startswith("docs: 1 comparison\n")


def test_with_nothing_to_measure_there_is_no_trial_and_no_record(
    root: Path, capsys: Capture
) -> None:
    assert main(["measure", "--operator", "weaken-rule"]) == ExitCode.NOTHING
    assert output(capsys) == (
        "fix: nothing to measure, because weaken-rule has nothing to change in the rules it "
        "exercises.\n\n"
        "not tried     CLAUDE.md  4 rules: the operator has nothing to change in them\n"
    )
    assert not (root / ".black-temple").exists()


@pytest.mark.parametrize(
    ("options", "said"),
    [
        (["--rule", "nowhere/"], "--rule nowhere/ matches no rule of the setup. Name a file"),
        (["--task", "fxi"], "has no task 'fxi'. Name one of: fix."),
    ],
)
def test_a_name_that_is_not_there_is_an_error(
    capsys: Capture, options: list[str], said: str
) -> None:
    assert main(["measure", *options]) == ExitCode.ERROR
    printed = capsys.readouterr()
    assert printed.out == ""
    assert said in printed.err


def test_an_operator_that_is_not_there_is_an_error(capsys: Capture) -> None:
    with pytest.raises(SystemExit) as ended:
        main(["measure", "--operator", "burn"])
    assert ended.value.code == ExitCode.ERROR
    assert "remove-section" in capsys.readouterr().err


def test_load_bearing_rules_alone_are_no_reason_to_act(capsys: Capture) -> None:
    assert main(["measure", "--rule", TESTS, "--operator", "remove-rule"]) == ExitCode.NOTHING
    text = output(capsys)
    assert "load-bearing  CLAUDE.md:6" in text
    assert CAVEAT not in text


def test_rules_that_back_each_other_up_are_said_to(write: Write, capsys: Capture) -> None:
    write({"CLAUDE.md": "# Sign\n- Add tests. Now.\n- Add tests. Later.\n"})
    assert main(["measure", "--quiet"]) == ExitCode.FINDINGS
    text = output(capsys)
    said = (
        "  Each of its rules alone is inert: they matter only together or with their heading, so "
        "remove at most one.\n"
    )
    assert text.count(said) == 1
    assert text.index("load-bearing  CLAUDE.md:1") < text.index(said)


def test_a_rule_tried_only_with_its_section_is_said_to_be(
    capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    stuck = replace(OPERATORS["remove-rule"], apply=lambda _text, _target: None)
    monkeypatch.setattr(_measure, "OPERATORS", {"remove-rule": stuck})
    main(["measure", "--quiet"])
    text = output(capsys)
    assert text.count("not tried") == 1
    assert (
        "\nnot tried alone  CLAUDE.md  2 rules: the operator cannot change them without changing "
        "another rule\n"
    ) in text


# Why it is open


def test_a_budget_that_ends_it_says_what_is_left(write: Write, capsys: Capture) -> None:
    strict = FILE.replace("trials = 300", "trials = 3").replace("effect = 1.0\nerror = 0.5", "")
    write({"black-temple.toml": strict})
    assert main(["measure", "--quiet"]) == ExitCode.BUDGET
    text = output(capsys)
    assert "At most 3 trials of the 140 it could take, 9 minutes.\n" in text
    left, _, stopped = findings(text).partition("Stopped after ")
    assert left == (
        'undecided     CLAUDE.md:1  "Style"  remove-section, 2 rules\n'
        "  fix: 1 of 1 passed without the change, 2 of 2 with it\n"
        "    The budget ended it first. Raise it, and the next run goes on from here.\n"
        "undecided     1 change not reached\n"
    )
    assert stopped.startswith("3 of at most 140 trials: the budget allows 3 trials. ")


def test_the_cap_says_what_to_raise(write: Write, capsys: Capture) -> None:
    strict = FILE.replace("trials = 20\neffect = 1.0\nerror = 0.5", "trials = 2")
    write({"black-temple.toml": strict})
    assert main(["measure", "--quiet", "--rule", PUSH]) == ExitCode.BUDGET
    text = output(capsys)
    assert "  fix: 2 of 2 passed without the change, 2 of 2 with it\n" in text
    assert "    Still open after 2 trials of each. Raise trials in [measure].\n" in text
    assert "Stopped" not in text


@pytest.mark.parametrize("cap", [1, 2])
@pytest.mark.parametrize(
    ("reason", "minutes", "code", "said"),
    [
        # A task has 300 seconds, so with fewer minutes than five it is the budget that ends it.
        (
            *(Reason.TIMEOUT, 4, ExitCode.BUDGET),
            "The budget ended its last trial. Raise minutes in [budget], and the next run goes on",
        ),
        (
            *(Reason.BUDGET, 9, ExitCode.BUDGET),
            "The budget ended its last trial. Raise cost in [budget], and the next run goes on",
        ),
        (Reason.TIMEOUT, 9, ExitCode.ERROR, "could not be judged. Correct what the errors name."),
    ],
    ids=["minutes", "cost", "error"],
)
def test_a_last_trial_that_the_budget_cut_short_says_what_to_raise(
    write: Write,
    capsys: Capture,
    monkeypatch: pytest.MonkeyPatch,
    cap: int,
    reason: Reason,
    minutes: int,
    code: ExitCode,
    said: str,
) -> None:
    run = ScriptedRunner.run
    left = [2 * cap]

    def cut(self: ScriptedRunner, request: Request) -> Session:
        left[0] -= 1
        return run(self, request) if left[0] else Session(failure=Failure(reason, "It ended."))

    monkeypatch.setattr(ScriptedRunner, "run", cut)
    file = FILE.replace("trials = 20\neffect = 1.0\nerror = 0.5", f"trials = {cap}")
    write({"black-temple.toml": file.replace("minutes = 9", f"minutes = {minutes}")})
    assert main(["measure", "--quiet", "--rule", PUSH]) == code
    text = output(capsys)
    assert ", 1 error\n    " in text
    assert said in text
    assert "Raise trials" not in text


def test_a_task_that_fails_anyway_cannot_show_an_effect(write: Write, capsys: Capture) -> None:
    never = FILE.replace("Add tests.", "Nowhere.").replace("trials = 20", "trials = 2")
    write({"black-temple.toml": never})
    assert main(["measure", "--quiet", "--rule", PUSH]) == ExitCode.BUDGET
    assert (
        "    The unchanged setup passes less often than the effect, 1, so no such drop can show. "
        "Make the task easier, or lower effect in [measure].\n"
    ) in output(capsys)


def test_a_side_without_a_judgement_is_named(write: Write, capsys: Capture) -> None:
    whole = 'when = { path = "CLAUDE.md", text = "Add tests." }\n'
    broken = '[[runner.session]]\ntask = "fix"\nsteps = [{ say = "x" }]\nerror = "It broke."\n\n'
    file = FILE.replace("cost = 0.01\n", f"{whole}\n{broken}").replace("trials = 20", "trials = 2")
    write({"black-temple.toml": file})
    assert main(["measure", "--quiet", "--rule", TESTS]) == ExitCode.ERROR
    text = output(capsys)
    assert ", 0 of 0 with it, 2 errors\n" in text
    assert (
        "    2 of 2 trials with the change could not be judged. Correct what the errors name.\n"
    ) in text


@pytest.mark.parametrize(
    ("good", "code", "said"),
    [
        (
            1,
            ExitCode.ERROR,
            "1 of 2 trials without the change and 1 of 2 trials with the change could not be",
        ),
        (2, ExitCode.BUDGET, "Still open after 3 trials of each."),
    ],
)
def test_errors_are_the_reason_where_they_used_up_half_of_the_trials(
    write: Write, capsys: Capture, good: int, code: ExitCode, said: str
) -> None:
    passes = '[[runner.session]]\ntask = "fix"\nsteps = [{ say = "done" }]\n'
    file = FILE.replace("effect = 1.0\nerror = 0.5\n", "").replace("cost = 0.01\n", "")
    file = file.replace("trials = 20", f"trials = {good + 1}")
    sessions = f'{passes * (good - 1)}{passes}error = "It broke."\n'
    write({"black-temple.toml": file.replace("[budget]", f"{sessions}\n[budget]")})
    assert main(["measure", "--quiet", "--rule", PUSH]) == code
    text = output(capsys)
    assert f", 2 errors\n    {said} " in text


def second_trial(keys: str) -> str:
    """Return a file with a cost limit, whose first trial with a change has these keys."""
    whole = 'cost = 0.01\nwhen = { path = "CLAUDE.md", text = "Be brief." }\n'
    other = f'[[runner.session]]\ntask = "fix"\nsteps = [{{ say = "x" }}]\n{keys}\n'
    strict = FILE.replace("effect = 1.0\nerror = 0.5\n", "")
    file = strict.replace("cost = 0.01\n", f"{whole}\n{other}")
    return file.replace("minutes = 9", "minutes = 9\ncost = 5")


def test_an_error_of_unknown_cost_is_to_be_corrected_first(write: Write, capsys: Capture) -> None:
    write({"black-temple.toml": second_trial('error = "It broke."')})
    assert main(["measure", "--quiet"]) == ExitCode.ERROR
    text = output(capsys)
    assert "1 error\n    Errors ended the measurement first. Correct them and run again.\n" in text
    assert text.endswith(
        "Stopped after 2 of at most 140 trials: the last trial ended in an error and did not say "
        "what it cost, so the limit of $5.00 cannot be kept. Correct the error first.\n"
    )


@pytest.mark.parametrize("trials", [2, 300])
def test_a_cost_that_is_not_known_is_not_called_a_spent_budget(
    write: Write, capsys: Capture, trials: int
) -> None:
    write({"black-temple.toml": second_trial("").replace("trials = 300", f"trials = {trials}")})
    assert main(["measure", "--quiet"]) == ExitCode.BUDGET
    text = output(capsys)
    assert (
        "    The measurement ended first, because the cost of a trial is not known; see the last "
        "line.\n"
    ) in text
    assert "Raise it" not in text
    assert "what a trial cost is not known" in text.splitlines()[-1]


# The trials of earlier runs


def test_a_finished_measurement_is_shown_again_without_a_trial(root: Path, capsys: Capture) -> None:
    assert main(["measure"]) == ExitCode.FINDINGS
    first = output(capsys)
    records = len(list(root.glob(".black-temple/records/*/fix*.json")))
    assert main(["measure"]) == ExitCode.FINDINGS
    again = output(capsys)
    assert again == (
        f"{PLAN}\n{findings(first)[: findings(first).index('Cost: ')]}"
        f"{records} trials of earlier runs count again; --fresh ignores such trials.\n"
    )
    assert main(["measure", "--fresh"]) == ExitCode.FINDINGS
    assert output(capsys) == first


@pytest.mark.parametrize("narrower", [["--rule", PUSH], ["--task", "fix"]])
def test_a_choice_made_after_a_look_is_said_to_be_judged_less_strictly(
    write: Write, capsys: Capture, narrower: list[str]
) -> None:
    write({"black-temple.toml": FILE + SECOND_TASK, "docs/CLAUDE.md": "- One.\n"})
    said = (
        " of earlier runs count again; --fresh ignores such trials.\n"
        "Rules or tasks picked after seeing earlier findings are judged less strictly than error "
        "says; --fresh measures them anew.\n"
    )
    main(["measure", *narrower])
    first = output(capsys)
    main(["measure", *narrower])
    again = output(capsys)
    main(["measure", *narrower, "--fresh"])
    fresh = output(capsys)
    main(["measure", *narrower, "--quiet"])
    quiet = output(capsys)
    main(["measure", "--task", "fix", "--task", "docs"])
    whole = output(capsys)  # all are named, so nothing was picked
    assert "of earlier runs count again" in whole
    assert said in again
    for text in (first, fresh, quiet, whole):
        assert "less strictly" not in text


def test_earlier_trials_of_another_version_are_said_not_to_count(
    root: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    main(["measure"])
    next(root.glob(".black-temple/records/*/fix-1.json")).unlink()
    capsys.readouterr()
    run = ScriptedRunner.run

    def updated(self: ScriptedRunner, request: Request) -> Session:
        return replace(run(self, request), version="2")

    monkeypatch.setattr(ScriptedRunner, "run", updated)
    assert main(["measure"]) == ExitCode.FINDINGS
    text = output(capsys)
    assert "\nA trial reported another model or version than those of earlier runs, so" in text
    assert "count again" not in text


def test_records_that_cannot_be_read_are_counted(root: Path, capsys: Capture) -> None:
    main(["measure"])
    record = next(root.glob(".black-temple/records/*/fix-1.json"))
    record.write_text("{", encoding="utf-8")
    capsys.readouterr()
    main(["measure"])
    assert (
        "1 file among the records was skipped: no record that can be read and relied on.\n"
    ) in output(capsys)


# What is too long to show


def test_a_long_list_is_cut(write: Write, capsys: Capture, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(measure, "LISTED", 1)
    write({f"{name}/CLAUDE.md": "- One.\n" for name in "abc"})
    main(["measure", "--quiet", "--operator", "remove-rule"])
    text = output(capsys)
    assert "inert         ... and 2 more; --rule and --task show a part of them\n" in text
    assert "unexercised   a/CLAUDE.md  1 rule: no task names it\n" in text
    assert "unexercised   ... and 2 more files\n" in text


def test_a_long_heading_is_cut_but_no_identifier(write: Write, capsys: Capture) -> None:
    text = SETUP.replace("# Style", f"# {'x' * 500}")
    write({"CLAUDE.md": text})
    main(["measure", "--quiet", "--rule", BRIEF])
    shown = output(capsys)
    assert "x" * 300 not in shown
    assert f"remove-rule, {split('CLAUDE.md', text)[0].id}\n" in shown


# What must not be shown


def test_a_secret_in_a_name_of_the_setup_is_never_shown(
    write: Write, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    hidden = "hollow-lantern-seven"
    monkeypatch.setenv("SOME_TOKEN", hidden)
    guidance = f"# {'x' * 90} {hidden}\n- Add tests.\n- Be kind.\n"  # where a heading is cut
    write(
        {
            f"{hidden}/CLAUDE.md": guidance,
            f"{hidden}-b/CLAUDE.md": "- One.\n",
            f"{hidden}-c/CLAUDE.md": "- Two.\n",
            f"{hidden}-env/pyvenv.cfg": "",
            "black-temple.toml": FILE.replace('"fix"', f'"{hidden}"')
            .replace('prompt = "Go."', f'prompt = "Go."\nrules = ["{hidden}/"]')
            .replace('path = "CLAUDE.md"', f'path = "{hidden}/CLAUDE.md"'),
        }
    )
    assert main(["measure"]) == ExitCode.FINDINGS
    main(["measure", "--rule", "CLAUDE.md"])
    printed = capsys.readouterr()
    text = printed.out + printed.err
    assert "hollow" not in text
    for shown in (
        "[redacted]: 1 comparison, then up to 2 more of single rules\n",
        "[redacted]: nothing to measure, ",
        "Not copied: [redacted]-env. ",
        "passed  [redacted] unchanged 1 ",
        "passed  [redacted] [redacted]/CLAUDE.md:3 remove-rule 1 ",
        "load-bearing  [redacted]/CLAUDE.md:2 ",
        "remove-rule, [redacted]/CLAUDE.md#",
        "  [redacted]: ",
        "unexercised   [redacted]-b/CLAUDE.md  1 rule",
        "unexercised   [redacted]-c/CLAUDE.md  1 rule",
    ):
        assert shown in text


def test_a_secret_in_the_folder_of_the_records_is_never_shown(
    tmp_path: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    hidden = "hollow-lantern-seven"
    monkeypatch.setenv("SOME_TOKEN", hidden)
    folder = tmp_path / hidden
    folder.mkdir()
    (folder / "CLAUDE.md").write_text(SETUP, encoding="utf-8")
    (folder / "black-temple.toml").write_text(FILE, encoding="utf-8")
    monkeypatch.chdir(folder)
    assert main(["measure"]) == ExitCode.FINDINGS
    printed = capsys.readouterr()
    assert "hollow" not in printed.out + printed.err
    (line,) = (line for line in printed.out.splitlines() if line.startswith("Records: "))
    assert "[redacted]" in line


def test_an_identifier_without_a_secret_can_be_given_to_rule_as_it_is_shown(
    write: Write, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("USER", "portal")  # such a name is hidden in a record
    write({"portal/CLAUDE.md": "- One.\n"})
    file = (FILE + SECOND_TASK).replace("docs/", "portal/")
    write({"black-temple.toml": file})
    main(["measure", "--quiet", "--task", "docs"])
    (rule,) = split("portal/CLAUDE.md", "- One.\n")
    assert f"portal/CLAUDE.md:1  remove-section, {rule.id}\n" in output(capsys)
