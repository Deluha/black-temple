"""The registry of betrayals: the only place that knows which there are."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

    from black_temple._betray.contract import Betrayal

BETRAYALS: Mapping[str, Betrayal] = MappingProxyType({})
"""Every betrayal by name, sorted."""
