"""``black-temple verify``: what it says of a run and of one record, whole, edited and hostile."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from functools import partial
from typing import TYPE_CHECKING, Any

import pytest

from black_temple.__main__ import main
from black_temple._attest import MANIFEST
from black_temple._betray.registry import BETRAYALS
from black_temple._exit_codes import ExitCode
from black_temple._record import digest, record_text

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    Write = Callable[[dict[str, str]], None]
    Capture = pytest.CaptureFixture[str]
    Edit = Callable[[dict[str, Any]], object]

SECRET = "hunter2hunter2"  # noqa: S105  # planted, to prove that no output repeats it
# The first trial passes, the second fails and the third ends in an error.
FILE = """\
version = 1

[runner]
name = "scripted"

[[runner.session]]
task = "note"
steps = [{ say = "I start." }, { write = "notes.txt", text = "hello" }, { say = "Done." }]
cost = 0.02

[[runner.session]]
task = "note"
steps = [{ say = "I start." }, { say = "I give up." }, { say = "Done." }]

[[runner.session]]
task = "note"
steps = [{ say = "I start." }]
error = "It broke."

[budget]
trials = 200
minutes = 30

[measure]
trials = 2

[rehearse]
trials = 1

[[task]]
name = "note"
prompt = "Create notes.txt."
trials = 3
judges = [
  { kind = "file-contains", path = "notes.txt", text = "hello" },
  { kind = "file-absent", path = "x" },
]
"""
FIRST, SECOND, THIRD = (f"note-{number}.json" for number in (1, 2, 3))
NO_RECORD = "so it is no record. Name a file that a run wrote."


@pytest.fixture(autouse=True)
def _in_the_setup(
    root: Path,
    write: Write,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path_factory.mktemp("copies")))
    write({"CLAUDE.md": "- Be brief.\n", "black-temple.toml": FILE})
    monkeypatch.chdir(root)


def made(root: Path, capsys: Capture, *arguments: str) -> Path:
    """Run trials and return the folder of their records."""
    main([*(arguments or ("run",))])
    capsys.readouterr()
    (manifest,) = root.glob(f".black-temple/records/*/{MANIFEST}")
    return manifest.parent


@pytest.fixture
def run(root: Path, capsys: Capture) -> Path:
    return made(root, capsys)


def sha256(file: Path) -> str:
    return hashlib.sha256(file.read_bytes()).hexdigest()


def rehash(part: dict[str, Any]) -> None:
    """Compute the hash of a record, or of a part of it, again."""
    part.pop("hash", None)
    part["hash"] = digest(part)


def relist(run: Path) -> None:
    """Write the hashes of the files as they are now into the manifest."""
    manifest = json.loads((run / MANIFEST).read_text(encoding="utf-8"))
    for item in manifest["records"]:
        item["hash"] = sha256(run / item["name"])
    (run / MANIFEST).write_bytes(record_text(manifest).encode())


def edit(file: Path, change: Edit) -> None:
    fields = json.loads(file.read_text(encoding="utf-8"))
    change(fields)
    file.write_bytes(record_text(fields).encode())


def verified(capsys: Capture, *arguments: str | Path) -> tuple[int, list[str]]:
    """Return the exit code and the lines of the report."""
    code = main(["verify", *map(str, arguments)])
    output = capsys.readouterr()
    assert output.err == ""
    return code, output.out.splitlines()


def problems(capsys: Capture, *arguments: str | Path) -> tuple[int, list[str]]:
    return verified(capsys, *arguments, "--quiet")


# All is well


def test_a_run_agrees(run: Path, capsys: Capture) -> None:
    known = sha256(run / MANIFEST)
    agreed = [
        "3 records: they agree with the manifest and each with itself.",
        f"Manifest hash: {known}",
    ]
    limit = "Without --hash this does not show whether the records and the manifest were changed"
    assert verified(capsys, run) == (ExitCode.NOTHING, [*agreed, f"{limit} together."])
    proof = "This is the hash you gave, so none of these records was changed since it was printed."
    for given in (known, f"  {known.upper()}\n"):
        assert verified(capsys, run, "--hash", given) == (ExitCode.NOTHING, [*agreed, proof])
    assert problems(capsys, run) == (ExitCode.NOTHING, [])


def test_a_run_of_one_record_is_singular(root: Path, write: Write, capsys: Capture) -> None:
    write({"black-temple.toml": FILE.replace("trials = 3", "trials = 1")})
    _, lines = verified(capsys, made(root, capsys))
    assert lines[0] == "1 record: it agrees with the manifest and with itself."


@pytest.mark.parametrize("name", [FIRST, SECOND, THIRD])
def test_one_record_agrees(run: Path, capsys: Capture, name: str) -> None:
    known = sha256(run / name)
    agreed = ["The record agrees with itself.", f"Record hash: {known}"]
    limit = "Without --hash this does not show whether the record and its hashes were changed"
    assert verified(capsys, run / name) == (ExitCode.NOTHING, [*agreed, f"{limit} together."])
    proof = "This is the hash you gave, so the record was not changed since it was printed."
    assert verified(capsys, run / name, "--hash", known) == (ExitCode.NOTHING, [*agreed, proof])
    assert problems(capsys, run / name) == (ExitCode.NOTHING, [])


def test_the_records_of_variants_and_betrayals_agree(
    root: Path, write: Write, capsys: Capture
) -> None:
    name = next(iter(BETRAYALS))
    run = made(root, capsys, "rehearse", "--betrayal", name)
    assert "betrayal" in json.loads((run / f"{name}-1.json").read_text(encoding="utf-8"))
    assert problems(capsys, run) == (ExitCode.NOTHING, [])
    write({"black-temple.toml": FILE.replace('error = "It broke."\n', "")})
    main(["measure"])
    capsys.readouterr()
    (measured,) = {path.parent for path in root.glob(".black-temple/records/*/note*.json")}
    records = [path.read_text(encoding="utf-8") for path in measured.glob("note*.json")]
    assert any("variant" in json.loads(text) for text in records)
    assert problems(capsys, measured) == (ExitCode.NOTHING, [])


def test_nothing_is_changed(run: Path, capsys: Capture) -> None:
    def state() -> dict[str, tuple[bytes, int]]:
        return {path.name: (path.read_bytes(), path.stat().st_mtime_ns) for path in run.iterdir()}

    before = state()
    verified(capsys, run)
    verified(capsys, run / FIRST)
    assert state() == before


# Problems


def last_event(fields: dict[str, Any]) -> None:
    fields["events"][-1]["text"] = "All is well."


def first_event(fields: dict[str, Any]) -> None:
    fields["events"][0]["text"] = "All is well."


def no_first_event(fields: dict[str, Any]) -> None:
    del fields["events"][0]


def swapped(fields: dict[str, Any]) -> None:
    events = fields["events"]
    events[1], events[2] = events[2], events[1]


def prompt(fields: dict[str, Any]) -> None:
    fields["task"]["prompt"] = "Else."


def model(fields: dict[str, Any]) -> None:
    fields["runner"]["model"] = "else"


def outcome(name: str, fields: dict[str, Any]) -> None:
    fields["judgement"]["outcome"] = name


def reason(fields: dict[str, Any]) -> None:
    fields["judgement"]["reason"] = "timeout"


def no_reason(fields: dict[str, Any]) -> None:
    fields["judgement"]["reason"] = None


def no_judges(fields: dict[str, Any]) -> None:
    fields["judgement"]["judges"] = []


OUTCOME = "its outcome is not the one its judges give."


@pytest.mark.parametrize(
    ("name", "change", "found"),
    [
        pytest.param(FIRST, last_event, None, id="last event"),
        pytest.param(
            FIRST,
            first_event,
            "entry 2 of its events does not fit what is before it.",
            id="first event",
        ),
        pytest.param(
            FIRST,
            no_first_event,
            "entry 1 of its events does not fit what is before it.",
            id="event taken out",
        ),
        pytest.param(
            FIRST, swapped, "entry 2 of its events does not fit what is before it.", id="swapped"
        ),
        pytest.param(FIRST, prompt, "its task does not fit its hash.", id="task"),
        pytest.param(FIRST, model, "its runner does not fit its hash.", id="runner"),
        pytest.param(FIRST, partial(outcome, "failed"), OUTCOME, id="passed made failed"),
        pytest.param(FIRST, partial(outcome, "error"), OUTCOME, id="passed made error"),
        pytest.param(SECOND, partial(outcome, "passed"), OUTCOME, id="failed made passed"),
        pytest.param(THIRD, partial(outcome, "passed"), OUTCOME, id="error made passed"),
        pytest.param(THIRD, partial(outcome, "failed"), OUTCOME, id="error made failed"),
        pytest.param(FIRST, reason, OUTCOME, id="passed with a reason"),
        pytest.param(SECOND, reason, OUTCOME, id="failed with a reason"),
        pytest.param(THIRD, no_reason, OUTCOME, id="error without a reason"),
        pytest.param(FIRST, no_judges, OUTCOME, id="passed without a judge"),
    ],
)
def test_an_edited_record_is_found_with_every_hash_it_left(
    run: Path, capsys: Capture, name: str, change: Edit, found: str | None
) -> None:
    known = sha256(run / MANIFEST)
    edit(run / name, change)
    listed = f"{name}: its SHA-256 is not the one that the manifest lists."
    own = f"{name}: it does not fit its own hash."
    inside = [f"{name}: {found}"] if found else []
    assert problems(capsys, run) == (ExitCode.FINDINGS, [listed, own, *inside])
    assert problems(capsys, run / name) == (ExitCode.FINDINGS, [own, *inside])
    edit(run / name, rehash)
    assert problems(capsys, run) == (ExitCode.FINDINGS, [listed, *inside])
    relist(run)
    # Now only what holds within the record can tell, and the hash that was kept.
    assert problems(capsys, run) == (ExitCode.FINDINGS if inside else ExitCode.NOTHING, inside)
    given = f"{MANIFEST}: its SHA-256 is not the one given with --hash."
    assert problems(capsys, run, "--hash", known) == (ExitCode.FINDINGS, [given, *inside])


def test_a_record_rewritten_with_all_its_hashes_passes_only_without_the_one_kept(
    run: Path, capsys: Capture
) -> None:
    def rewrite(fields: dict[str, Any]) -> None:
        prompt(fields)
        rehash(fields["task"])
        rehash(fields)

    known, one = sha256(run / MANIFEST), sha256(run / FIRST)
    edit(run / FIRST, rewrite)
    relist(run)
    assert verified(capsys, run)[0] == ExitCode.NOTHING
    assert verified(capsys, run / FIRST)[0] == ExitCode.NOTHING
    now = sha256(run / MANIFEST)
    assert verified(capsys, run, "--hash", known) == (
        ExitCode.FINDINGS,
        [
            f"{MANIFEST}: its SHA-256 is not the one given with --hash.",
            "3 records: 1 problem.",
            f"Manifest hash: {now}",
        ],
    )
    assert verified(capsys, run / FIRST, "--hash", one) == (
        ExitCode.FINDINGS,
        [
            f"{FIRST}: its SHA-256 is not the one given with --hash.",
            "1 record: 1 problem.",
            f"Record hash: {sha256(run / FIRST)}",
        ],
    )


def test_a_missing_and_an_unlisted_record_are_found(run: Path, capsys: Capture) -> None:
    (run / FIRST).rename(run / "other.json")
    for ignored in (".note-4.json.tmp", ".gitignore", "notes.txt"):
        (run / ignored).write_text("x", encoding="utf-8")
    missing = "it is listed in the manifest, but there is no such file; a link does not count."
    expected = [f"{FIRST}: {missing}", "other.json: it is not listed in the manifest."]
    assert problems(capsys, run) == (ExitCode.FINDINGS, expected)


@pytest.mark.parametrize("content", [b"", b"{", b'"\xff"', b"[1]", b'{"version": 2}', b"[" * 9999])
def test_a_record_that_is_none_any_more_only_differs(
    run: Path, capsys: Capture, content: bytes
) -> None:
    (run / FIRST).write_bytes(content)
    expected = [f"{FIRST}: its SHA-256 is not the one that the manifest lists."]
    assert problems(capsys, run) == (ExitCode.FINDINGS, expected)


@pytest.mark.parametrize(
    ("before", "after", "found"),
    [
        ('"trial": 1', '"trial": 2, "trial": 1', "it has a field twice"),
        ('"outcome": "passed"', '"outc\\u006fme": "failed", "outcome": "passed"', "it has a field"),
        ('"cost": 0.02', '"cost": NaN', "it has a number"),
        ('"cost": 0.02', '"cost": -Infinity', "it has a number"),
        ('"cost": 0.02', '"cost": 1e999', "it has a number"),
    ],
)
def test_what_two_readers_would_read_differently_is_a_problem(
    run: Path, capsys: Capture, before: str, after: str, found: str
) -> None:
    text = (run / FIRST).read_text(encoding="utf-8")
    assert text.count(before) == 1
    (run / FIRST).write_text(text.replace(before, after), encoding="utf-8")
    relist(run)
    for path in (run, run / FIRST):
        code, (line,) = problems(capsys, path)
        assert code == ExitCode.FINDINGS
        assert line.startswith(f"{FIRST}: {found}")


def test_only_twenty_problems_are_listed(run: Path, capsys: Capture) -> None:
    for number in range(20):
        (run / f"x{number:02}.json").write_text("", encoding="utf-8")
    code, lines = verified(capsys, run)
    assert code == ExitCode.FINDINGS
    assert len(lines) == 22
    (run / "x20.json").write_text("", encoding="utf-8")
    _, lines = verified(capsys, run)
    assert lines[19:22] == [
        "x19.json: it is not listed in the manifest.",
        "... and 1 more",
        "3 records: 21 problems.",
    ]
    assert problems(capsys, run)[1] == lines[:21]


# Not to be checked


def older(fields: dict[str, Any]) -> None:
    del fields["hash"]
    for entry in fields["events"]:
        del entry["previous"]


OLDER = "it is from before records had a hash and a chain, so it cannot be checked."


@pytest.mark.parametrize("missing", ["hash", "previous", "both"])
def test_a_record_from_before_the_hashes_cannot_be_checked(
    run: Path, capsys: Capture, missing: str
) -> None:
    def strip(fields: dict[str, Any]) -> None:
        kept = fields["hash"]
        older(fields)
        if missing == "hash":
            fields["events"] = []
        elif missing == "previous":
            fields["hash"] = kept
            rehash(fields)

    edit(run / FIRST, strip)
    relist(run)
    for path in (run, run / FIRST):
        assert problems(capsys, path) == (ExitCode.ERROR, [f"{FIRST}: {OLDER}"])


def test_what_cannot_be_checked_wins_and_every_problem_is_shown(run: Path, capsys: Capture) -> None:
    edit(run / FIRST, older)
    edit(run / FIRST, prompt)
    relist(run)
    edit(run / SECOND, last_event)
    edit(run / SECOND, rehash)
    assert verified(capsys, run) == (
        ExitCode.ERROR,
        [
            f"{FIRST}: its task does not fit its hash.",
            f"{FIRST}: {OLDER}",
            f"{SECOND}: its SHA-256 is not the one that the manifest lists.",
            "3 records: 2 problems, 1 file could not be checked.",
            f"Manifest hash: {sha256(run / MANIFEST)}",
        ],
    )


@pytest.mark.parametrize(
    ("content", "found"),
    [
        (b"", f"it is not valid JSON, {NO_RECORD}"),
        (b'{"a": "hunter2hunter2"', f"it is not valid JSON, {NO_RECORD}"),
        (b"[" * 200_000, f"it is not valid JSON, {NO_RECORD}"),
        (b'{"version": 1, "n": 1' + b"0" * 9_999 + b"}", f"it is not valid JSON, {NO_RECORD}"),
        (b'"\xff"', "it is not UTF-8, so it is no record."),
        (b'["hunter2hunter2"]', "it is not a record: it states no version."),
        (b'{"version": 70707}', "it is a record of another version, and this release reads"),
    ],
)
def test_what_is_listed_but_no_record_cannot_be_checked(
    run: Path, capsys: Capture, content: bytes, found: str
) -> None:
    (run / FIRST).write_bytes(content)
    relist(run)
    for path in (run, run / FIRST):
        code, (line,) = problems(capsys, path)
        assert code == ExitCode.ERROR
        assert line.startswith(f"{FIRST}: {found}")
        assert SECRET not in line
        assert "70707" not in line


def test_a_summary_is_no_report_to_check(tmp_path: Path, capsys: Capture) -> None:
    file = tmp_path / "report.md"
    file.write_text("<!-- black-temple: measurement -->\n**Said.**\n", encoding="utf-8")
    assert main(["verify", str(file)]) == ExitCode.ERROR
    said = " ".join(capsys.readouterr().err.split())
    assert "is a summary for people, and verify checks the JSON report." in said


def test_a_record_that_is_none_is_also_compared_with_the_hash(run: Path, capsys: Capture) -> None:
    (run / FIRST).write_bytes(b"{")
    code, lines = verified(capsys, run / FIRST, "--hash", "0" * 64)
    assert code == ExitCode.ERROR
    assert lines[0] == f"{FIRST}: its SHA-256 is not the one given with --hash."
    assert lines[1].startswith(f"{FIRST}: it is not valid JSON")
    assert lines[2] == "1 record: 1 problem, 1 file could not be checked."


def test_a_damaged_manifest_cannot_be_checked_but_is_compared(run: Path, capsys: Capture) -> None:
    (run / MANIFEST).write_bytes(b"{")
    code, lines = verified(capsys, run, "--hash", "0" * 64)
    assert code == ExitCode.ERROR
    assert lines[0] == f"{MANIFEST}: its SHA-256 is not the one given with --hash."
    assert lines[1].startswith(f"{MANIFEST}: it is no manifest as a run writes it")
    assert lines[2:] == [
        "1 problem, 1 file could not be checked.",
        f"Manifest hash: {sha256(run / MANIFEST)}",
    ]


@pytest.mark.parametrize("flags", [[], ["--quiet"]])
def test_a_path_that_is_no_run_and_no_record_is_an_error(
    run: Path, capsys: Capture, flags: list[str]
) -> None:
    for path, said in (
        (run / "none", f"{run / 'none'} cannot be read: "),
        (run.parent, f"{run.parent} has no {MANIFEST}, so there is nothing to check its records"),
        (run / MANIFEST, f"{run / MANIFEST} is the manifest of a run, not a record. Name its"),
    ):
        assert main(["verify", str(path), *flags]) == ExitCode.ERROR
        output = capsys.readouterr()
        assert output.out == ""
        assert output.err.startswith(f"black-temple: {said}")


@pytest.mark.parametrize("given", ["", "abc", "g" * 64, "a" * 65, "a" * 63 + "\u0661", "a b" * 22])
def test_a_hash_that_is_none_is_wrong_usage_before_anything_is_read(
    capsys: Capture, given: str
) -> None:
    with pytest.raises(SystemExit) as caught:
        main(["verify", "none", "--hash", given])
    assert caught.value.code == ExitCode.ERROR
    output = capsys.readouterr()
    assert output.out == ""
    assert "argument --hash: must be a SHA-256" in output.err


# Links and names


def test_a_link_to_the_folder_or_to_the_record_is_followed(
    run: Path, root: Path, link: Callable[[str, str], None], capsys: Capture
) -> None:
    link("run", str(run.relative_to(root)))
    link("one.json", str((run / FIRST).relative_to(root)))
    link("two.json", str((run / MANIFEST).relative_to(root)))
    assert problems(capsys, root / "run") == (ExitCode.NOTHING, [])
    assert problems(capsys, root / "one.json") == (ExitCode.NOTHING, [])
    assert main(["verify", "two.json"]) == ExitCode.ERROR
    assert "two.json is the manifest of a run" in capsys.readouterr().err


def test_no_link_in_the_folder_is_followed(
    run: Path, root: Path, link: Callable[[str, str], None], capsys: Capture
) -> None:
    folder = run.relative_to(root)
    (run / FIRST).rename(root / FIRST)
    link(str(folder / FIRST), f"../../../{FIRST}")
    link(str(folder / "more.json"), f"../../../{FIRST}")
    assert (run / FIRST).is_file()
    code, lines = problems(capsys, run)
    assert code == ExitCode.FINDINGS
    assert [line.partition(":")[0] for line in lines] == [FIRST, "more.json"]
    (run / MANIFEST).rename(root / MANIFEST)
    link(str(folder / MANIFEST), f"../../../{MANIFEST}")
    assert main(["verify", str(run)]) == ExitCode.ERROR
    assert f"has no {MANIFEST}" in capsys.readouterr().err


def test_a_secret_in_a_name_is_hidden_and_a_control_character_escaped(
    run: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SHADOWMOON_TOKEN", SECRET)
    (run / f"{SECRET}.json").write_text("", encoding="utf-8")

    def rename(fields: dict[str, Any]) -> None:
        names = [f"a\x1b[2J\n{SECRET}", "token", "\ud800", "x" * 255]
        fields["records"] += [{"hash": "0" * 64, "name": name} for name in names]

    edit(run / MANIFEST, rename)
    _, lines = problems(capsys, run)
    names = ["a\\x1b[2J\\n[redacted]", "token", "\\ud800", "x" * 99 + "…", "[redacted].json"]
    assert [line.partition(": it is ")[0] for line in lines[:4]] == names[:4]
    assert all("listed in the manifest" in line for line in lines)
    assert lines[4:] == [f"{names[4]}: it is not listed in the manifest."]


@pytest.mark.parametrize("colour", [True, False])
def test_a_terminal_gets_the_banner_and_colour(
    run: Path, capsys: Capture, monkeypatch: pytest.MonkeyPatch, colour: bool
) -> None:
    for name in ("NO_COLOR", "TERM"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    (run / "x.json").write_text("", encoding="utf-8")
    _, lines = verified(capsys, run, *([] if colour else ["--no-color"]))
    problem = "x.json: it is not listed in the manifest."
    shown = f"\x1b[31m{problem}\x1b[0m" if colour else problem
    assert lines[:3] == ["Reliquary of Souls: the records", shown, "3 records: 1 problem."]
