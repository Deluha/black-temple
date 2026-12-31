"""The registry of operators: the only place that knows which there are."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

from black_temple._mutate.remove import REMOVE_RULE

if TYPE_CHECKING:
    from collections.abc import Mapping

    from black_temple._mutate.contract import Operator

OPERATORS: Mapping[str, Operator] = MappingProxyType(
    {
        REMOVE_RULE.name: REMOVE_RULE,
    }
)
"""Every operator by name, sorted."""
