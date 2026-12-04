"""Project Black Temple: preflight readiness checks as code.

Declare what a job needs before it runs (tools, versions, settings, files, endpoints), and get
one verdict: prepared, or not prepared and why.
"""

from importlib.metadata import version as _version

__version__: str = _version("black-temple")
"""The installed version of the package, read from its distribution metadata."""

__all__ = ["__version__"]
