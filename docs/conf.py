"""Sphinx configuration for the Project Black Temple documentation."""

from __future__ import annotations

from importlib.metadata import version as _version
from typing import TYPE_CHECKING

import black_temple

if TYPE_CHECKING:
    from docutils.nodes import Element
    from sphinx.addnodes import pending_xref
    from sphinx.application import Sphinx
    from sphinx.environment import BuildEnvironment

project = "Project Black Temple"
author = "The Project Black Temple authors"
copyright = "the Project Black Temple authors, MIT licence"  # Sphinx's setting name
release = _version("black-temple")
version = release

extensions = [
    "myst_parser",
    "autoapi.extension",
    "sphinx.ext.napoleon",
]

source_suffix = {".rst": "restructuredtext", ".md": "markdown"}
exclude_patterns = ["_build"]
nitpicky = True
# The standard library's documentation is not fetched: the build stays offline.
nitpick_ignore = [("py:class", "pathlib.Path"), ("py:class", "os.PathLike")]

myst_enable_extensions = ["colon_fence", "deflist"]
myst_heading_anchors = 3

autoapi_type = "python"
autoapi_dirs = ["../src/black_temple"]
autoapi_root = "reference/api"
autoapi_options = ["members", "imported-members", "show-module-summary"]
autoapi_keep_files = False
autoapi_add_toctree_entry = False
autodoc_typehints = "description"

napoleon_google_docstring = True
napoleon_numpy_docstring = False

html_theme = "furo"
html_title = f"Project Black Temple {release}"
html_show_sourcelink = False


def _link_public_name(
    app: Sphinx, env: BuildEnvironment, node: pending_xref, contnode: Element
) -> Element | None:
    """Resolve ``black_temple._module.Name`` to the public ``black_temple.Name``."""
    module, _, name = node.get("reftarget", "").rpartition(".")
    if not module.startswith("black_temple._") or name not in black_temple.__all__:
        return None
    node["reftarget"] = f"black_temple.{name}"
    document = node.get("refdoc", "")
    return env.get_domain("py").resolve_xref(
        env, document, app.builder, node["reftype"], node["reftarget"], node, contnode
    )


def setup(app: Sphinx) -> None:
    """Register the resolver of public names."""
    app.connect("missing-reference", _link_public_name)
