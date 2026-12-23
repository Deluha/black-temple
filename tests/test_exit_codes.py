"""The exit-code table: pipelines branch on these numbers."""

from black_temple._exit_codes import ExitCode


def test_the_numbers_are_the_documented_ones() -> None:
    assert {code.name: code.value for code in ExitCode} == {
        "NOTHING": 0,
        "FINDINGS": 1,
        "ERROR": 2,
        "BUDGET": 3,
    }
