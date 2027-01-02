"""Strict reading of a TOML table: every key is known, typed and named when it is wrong."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from black_temple._errors import ExperimentError

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

_DRIVE = re.compile(r"[A-Za-z]:")


class Table:
    """One table of the experiment file; ``done`` refuses every key that nobody asked for.

    A message names the place and the key, never the value, which might be a secret put in the
    wrong file.
    """

    def __init__(self, values: Mapping[str, object], place: str = "") -> None:
        """Wrap ``values``; ``place`` says where the table is, such as ``task[2]``."""
        self._values = values
        self._place = place
        self._known: set[str] = set()

    def __contains__(self, key: str) -> bool:
        """Return whether the table has the key."""
        return key in self._values

    def name(self, key: str) -> str:
        """Return what a message calls a key: the place of the table, then the key."""
        return f"{self._place}.{key}" if self._place else key

    def is_null(self, key: str) -> bool:
        """Return whether the key is there without a value, as JSON can say it and TOML cannot."""
        self._known.add(key)
        return key in self._values and self._values[key] is None

    def error(self, key: str, problem: str) -> ExperimentError:
        """Return the error that says what is wrong with a key."""
        return ExperimentError(f"{self.name(key)} {problem}.")

    def text(self, key: str, default: str | None = None) -> str:
        """Return a text that is not empty."""
        value = self._get(key, default)
        if not isinstance(value, str) or not value.strip():
            raise self.error(key, "must be a text that is not empty")
        return self._usable(key, value)

    def any_text(self, key: str, default: str = "", *, nul: bool = False) -> str:
        """Return a text, which may be empty, and with ``nul`` may hold the character U+0000."""
        value = self._get(key, default)
        if not isinstance(value, str):
            raise self.error(key, "must be a text")
        return value if nul else self._usable(key, value)

    def optional_text(self, key: str) -> str | None:
        """Return a text that is not empty, or None where the key is missing."""
        self._known.add(key)
        return self.text(key) if key in self._values else None

    def choice(self, key: str, choices: Sequence[str], default: str | None = None) -> str:
        """Return one of ``choices``."""
        value = self._get(key, default)
        if not isinstance(value, str) or value not in choices:
            raise self.error(key, f"must be one of {', '.join(choices)}")
        return value

    def path(self, key: str) -> str:
        """Return a relative path that stays inside its folder."""
        value = self.text(key)
        parts = value.split("/")
        if "\\" in value or _DRIVE.match(value) or value.startswith(("/", "~")) or ".." in parts:
            raise self.error(key, "must be a relative path with / that stays inside its folder")
        kept = [part for part in parts if part not in {"", "."}]
        if not kept:
            raise self.error(key, "must name something inside its folder")
        return "/".join(kept)

    def whole(self, key: str, default: int | None = None, *, least: int = 1) -> int:
        """Return a whole number of at least ``least``."""
        value = self._get(key, default)
        if isinstance(value, bool) or not isinstance(value, int) or value < least:
            raise self.error(key, f"must be a whole number of at least {least}")
        return value

    def flag(self, key: str) -> bool:
        """Return true or false."""
        value = self._get(key, None)
        if not isinstance(value, bool):
            raise self.error(key, "must be true or false")
        return value

    def number(self, key: str, default: float | None = None) -> float:
        """Return a number above 0."""
        value = self._get(key, default)
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise self.error(key, "must be a number above 0")
        if not 0 < value < float("inf"):  # which leaves out nan as well
            raise self.error(key, "must be a number above 0")
        try:
            return float(value)
        except OverflowError:
            raise self.error(key, "must be a smaller number") from None

    def optional_number(self, key: str) -> float | None:
        """Return a number above 0, or None where the key is missing."""
        self._known.add(key)
        return self.number(key) if key in self._values else None

    def texts(self, key: str) -> tuple[str, ...]:
        """Return an array of texts, empty where the key is missing."""
        value = self._get(key, ())
        if not isinstance(value, list | tuple) or not all(
            isinstance(item, str) and item for item in value
        ):
            raise self.error(key, "must be an array of texts")
        return tuple(value)

    def entries(self, key: str) -> Sequence[object]:
        """Return an array as it is."""
        value = self._get(key, None)
        if not isinstance(value, list):
            raise self.error(key, "must be an array")
        return value

    def values(self, key: str) -> Mapping[str, object]:
        """Return a table as it is, empty where the key is missing."""
        value = self._get(key, {})
        if not isinstance(value, dict):
            raise self.error(key, "must be a table")
        return value

    def table(self, key: str, *, required: bool = False) -> Table:
        """Return a table to read further, empty where the key is missing and not required."""
        if required:
            self._get(key, None)
        return Table(self.values(key), self.name(key))

    def tables(self, key: str, *, least: int = 1) -> list[Table]:
        """Return an array of tables, which holds at least one unless ``least`` is 0."""
        value = self._get(key, None)
        if not isinstance(value, list) or len(value) < least:
            size = "at least one table" if least else "tables"
            raise self.error(key, f"must be an array of {size}")
        found = []
        for number, item in enumerate(value, start=1):
            place = f"{key}[{number}]"
            if not isinstance(item, dict):
                raise self.error(place, "must be a table")
            found.append(Table(item, self.name(place)))
        return found

    def done(self) -> None:
        """Refuse the keys that nobody asked for.

        Raises:
            ExperimentError: There is one; the message names it and the keys that are known.
        """
        if unknown := sorted(self._values.keys() - self._known):
            known = ", ".join(sorted(self._known))
            raise self.error(unknown[0], f"is not a known key. Known here: {known}")

    def _get(self, key: str, default: object) -> object:
        self._known.add(key)
        value = self._values.get(key, default)
        if value is None:
            raise self.error(key, "is missing")
        return value

    def _usable(self, key: str, value: str) -> str:
        if "\0" in value:  # neither a path nor an argument of a program can hold it
            raise self.error(key, "must not contain the character U+0000")
        return value
