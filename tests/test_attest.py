"""The manifest: its text, and the hashes of the records and of itself."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from black_temple._attest import MANIFEST, Manifest
from black_temple._output import RunDirectory

if TYPE_CHECKING:
    from pathlib import Path


def test_a_manifest_has_the_layout_of_the_reference() -> None:
    manifest = Manifest()
    manifest.add("note-2.json", "é\n")
    manifest.add("note-1.json", "")
    first, second = (hashlib.sha256(content).hexdigest() for content in ("é\n".encode(), b""))
    assert manifest.text == (
        f"""\
{{
  "records": [
    {{
      "hash": "{first}",
      "name": "note-2.json"
    }},
    {{
      "hash": "{second}",
      "name": "note-1.json"
    }}
  ],
  "version": 1
}}
"""
    )


def test_its_hash_is_that_of_its_file(tmp_path: Path) -> None:
    manifest = Manifest()
    manifest.add("é-1.json", "{}\n")
    file = RunDirectory(tmp_path).write(MANIFEST, manifest.text)
    assert manifest.hash == hashlib.sha256(file.read_bytes()).hexdigest()
