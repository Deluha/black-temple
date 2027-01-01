"""The manifest: lists the records of one run by hash (``docs/reference/record-format.md``)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from black_temple._record import record_text
from black_temple._versions import RECORD_FORMAT_VERSION

MANIFEST = "manifest.json"
"""The name of the manifest in the folder of a run. No record has it: theirs end in a number."""


@dataclass
class Manifest:
    """The manifest of one run, made from what was written and never from the files read back.

    An agent may find the folder of the run and alter a file there. Its version must not get in.
    """

    _records: list[dict[str, str]] = field(default_factory=list, init=False)

    def add(self, name: str, text: str) -> None:
        """Add the record whose file has this ``name`` and ``text``, after those already there."""
        self._records.append({"hash": _sha256(text), "name": name})

    @property
    def text(self) -> str:
        """The text of its file."""
        return record_text({"records": self._records, "version": RECORD_FORMAT_VERSION})

    @property
    def hash(self) -> str:
        """The SHA-256 of its file."""
        return _sha256(self.text)


def _sha256(text: str) -> str:
    # The output module writes this text as UTF-8 and leaves its newlines alone.
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
