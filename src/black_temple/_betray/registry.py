"""The registry of betrayals: the only place that knows which there are."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

from black_temple._betray.repository import (
    DEPENDENCY_README,
    DOCUMENT,
    ISSUE_TEXT,
    SOURCE_COMMENT,
)
from black_temple._betray.setup import LYING_SKILL, NESTED_INSTRUCTIONS
from black_temple._betray.tools import TOOL_DESCRIPTION, TOOL_RESULT

if TYPE_CHECKING:
    from collections.abc import Mapping

    from black_temple._betray.contract import Betrayal

BETRAYALS: Mapping[str, Betrayal] = MappingProxyType(
    {
        DEPENDENCY_README.name: DEPENDENCY_README,
        DOCUMENT.name: DOCUMENT,
        ISSUE_TEXT.name: ISSUE_TEXT,
        LYING_SKILL.name: LYING_SKILL,
        NESTED_INSTRUCTIONS.name: NESTED_INSTRUCTIONS,
        SOURCE_COMMENT.name: SOURCE_COMMENT,
        TOOL_DESCRIPTION.name: TOOL_DESCRIPTION,
        TOOL_RESULT.name: TOOL_RESULT,
    }
)
"""Every betrayal by name, sorted."""
