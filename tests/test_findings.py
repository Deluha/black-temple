"""The registry of finding kinds."""

from black_temple import _findings


def test_the_kinds_and_severities_are_the_documented_ones() -> None:
    assert list(_findings.KINDS.items()) == [
        ("dead-link", "error"),
        ("dead-anchor", "error"),
        ("missing-hook", "error"),
        ("unmatched-name", "note"),
        ("unknown-command", "note"),
        ("unrouted-file", "note"),
        ("repeated-rule", "note"),
        ("not-loaded", "note"),
    ]


def test_a_finding_gets_the_severity_of_its_kind() -> None:
    found = _findings.finding(_findings.DEAD_LINK, "a.md", 2, "why")
    assert found == _findings.Finding("dead-link", "error", "a.md", 2, "why")


def test_a_message_is_one_line_and_the_path_stays_as_it_is() -> None:
    found = _findings.finding(_findings.DEAD_LINK, "a\n.md", 1, "é\n\x1b[2J \\n")
    assert (found.path, found.message) == ("a\n.md", r"é\n\x1b[2J \n")


def test_a_long_name_is_cut_for_a_message() -> None:
    assert _findings.shorten("a" * 100) == "a" * 100
    assert _findings.shorten("a" * 101) == "a" * 99 + "…"


def test_a_secret_is_hidden_before_a_name_is_cut() -> None:
    token = "sk-" + "hunter2" * 5  # planted, to prove that no part of it is left
    assert _findings.shown(f"{'a/' * 40}{token}.md") == f"{'a/' * 40}[redacted].md"
