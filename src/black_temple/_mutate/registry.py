"""The registry of operators: the only place that knows which there are."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

from black_temple._mutate.move import MOVE_RULE
from black_temple._mutate.remove import REMOVE_RULE, REMOVE_SECTION
from black_temple._mutate.weaken import WEAKEN_RULE

if TYPE_CHECKING:
    from collections.abc import Mapping

    from black_temple._mutate.contract import Operator

OPERATORS: Mapping[str, Operator] = MappingProxyType(
    {
        MOVE_RULE.name: MOVE_RULE,
        REMOVE_RULE.name: REMOVE_RULE,
        REMOVE_SECTION.name: REMOVE_SECTION,
        WEAKEN_RULE.name: WEAKEN_RULE,
    }
)
"""Every operator by name, sorted."""

DEFAULT_OPERATOR = REMOVE_SECTION.name
"""The name of the operator for an experiment that names none."""
