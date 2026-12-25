"""The user guide's tables say what the code does."""

import re
from pathlib import Path

from black_temple._exit_codes import ExitCode
from black_temple._findings import KINDS

GUIDE = (Path(__file__).parents[1] / "docs" / "user-guide.md").read_text(encoding="utf-8")


def test_the_guide_lists_every_kind_with_its_severity() -> None:
    assert re.findall(r"^\| `([a-z-]+)` \| (\w+) \|", GUIDE, re.MULTILINE) == list(KINDS.items())


def test_the_guide_lists_the_exit_codes_of_the_survey() -> None:
    documented = [int(code) for code in re.findall(r"^\| (\d+) \|", GUIDE, re.MULTILINE)]
    assert documented == [ExitCode.NOTHING, ExitCode.FINDINGS, ExitCode.ERROR]
