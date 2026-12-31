"""The exception hierarchy: every error the library raises derives from ``BlackTempleError``."""


class BlackTempleError(Exception):
    """The base of every error a caller may catch."""


class SetupError(BlackTempleError):
    """The setup cannot be read."""


class ExperimentError(BlackTempleError):
    """The experiment file cannot be read, or what it says does not hold."""
