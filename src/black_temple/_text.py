"""Text from the setup under survey, made safe to show."""

from __future__ import annotations


def printable(text: str) -> str:
    """Return ``text`` with every character that cannot be printed replaced by its escape."""
    return "".join(
        char if char.isprintable() else char.encode("unicode_escape").decode("ascii")
        for char in text
    )
