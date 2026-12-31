"""Text made safe to show, and the wording that several messages share."""

from __future__ import annotations

_CENT = 0.01


def printable(text: str) -> str:
    """Return ``text`` with every character that cannot be printed replaced by its escape."""
    return "".join(
        char if char.isprintable() else char.encode("unicode_escape").decode("ascii")
        for char in text
    )


def count(number: float, noun: str) -> str:
    """Return a number with its noun, in the plural unless there is exactly one."""
    shown = int(number) if number == int(number) else number
    return f"{shown} {noun}" if number == 1 else f"{shown} {noun}s"


def dollars(amount: float) -> str:
    """Return an amount of US dollars, with more than two digits only where it is below a cent."""
    return f"${amount:.2f}" if amount >= _CENT or not amount else f"${amount:.1g}"
