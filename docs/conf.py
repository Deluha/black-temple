"""Sphinx configuration for the Project Black Temple documentation."""

from importlib.metadata import version as _version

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
