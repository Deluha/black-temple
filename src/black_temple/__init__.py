"""Project Black Temple: assurance for AI agent setups.

Measure which instructions an agent follows, rehearse betrayals with harmless canaries against the
setup, and keep a verifiable record of every trial behind a finding.
"""

from importlib.metadata import version as _version

from black_temple._errors import BlackTempleError, SetupError
from black_temple._findings import Finding
from black_temple._setup.discovery import SetupFile
from black_temple._setup.model import Setup, load_setup
from black_temple._setup.rules import Rule
from black_temple._survey.survey import survey

__version__: str = _version("black-temple")
"""The installed version of the package, read from its distribution metadata."""

__all__ = [
    "BlackTempleError",
    "Finding",
    "Rule",
    "Setup",
    "SetupError",
    "SetupFile",
    "__version__",
    "load_setup",
    "survey",
]
