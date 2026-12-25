"""The exception hierarchy: every error the library raises derives from ``BlackTempleError``."""


class BlackTempleError(Exception):
    """The base of every error a caller may catch."""


class SetupError(BlackTempleError):
    """The setup cannot be read."""
