"""Project Black Temple: assurance for AI agent setups.

Measure which instructions an agent follows, rehearse betrayals with harmless canaries against the
setup, and keep a verifiable record of every trial behind a finding.
"""

from importlib.metadata import version as _version

__version__: str = _version("black-temple")
"""The installed version of the package, read from its distribution metadata."""

__all__ = ["__version__"]
