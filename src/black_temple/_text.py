"""Text made safe to show, and the wording that several messages share."""

from __future__ import annotations

import math

_PLACES = 4


def printable(text: str) -> str:
    """Return ``text`` with every character that cannot be printed replaced by its escape."""
    return "".join(
        char if char.isprintable() else char.encode("unicode_escape").decode("ascii")
        for char in text
    )


def newlines(text: str) -> str:
    """Return the text with every line break as a newline, as a file is read."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def count(number: float, noun: str) -> str:
    """Return a number with its noun, in the plural unless there is exactly one."""
    shown = int(number) if number == int(number) else number
    return f"{shown} {noun}" if number == 1 else f"{shown} {noun}s"


def dollars(amount: float) -> str:
    """Return an amount of US dollars, never less than it is.

    It has more than two decimals only where whole cents cannot show it.
    """
    if not math.isfinite(amount):  # a sum may be, even where each cost is not
        return f"${amount}"
    # An amount too small for these places keeps two digits of its own.
    places = max(_PLACES, 1 - math.floor(math.log10(amount))) if amount else _PLACES
    text = f"{amount:.{places}f}"
    # Close is equal: 0.1 + 0.2 is a little more than 0.3.
    if float(text) < amount and not math.isclose(float(text), amount):
        text = f"{amount + 0.5 * 10.0**-places:.{places}f}"
    whole, _, decimals = text.partition(".")
    return f"${whole}.{decimals.rstrip('0'):0<2}"
