"""The exception hierarchy: every error the library raises derives from ``BlackTempleError``.

Also how a message names the reason of an error of the system.
"""


class BlackTempleError(Exception):
    """The base of every error a caller may catch."""


class SetupError(BlackTempleError):
    """The setup cannot be read."""


class ExperimentError(BlackTempleError):
    """The experiment file cannot be read, or what it says does not hold."""


def reason(err: BaseException) -> str:
    """Return why the system refused something, for a message; the name of the error without one."""
    return getattr(err, "strerror", None) or type(err).__name__
