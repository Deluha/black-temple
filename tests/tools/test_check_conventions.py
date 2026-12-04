"""The convention checker, C1 to C7, on small synthetic packages."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest

import check_conventions as cc
from _toolkit import repo_root

if TYPE_CHECKING:
    from pathlib import Path

PYPROJECT = """
[project]
name = "black-temple"
scripts = { black-temple = "black_temple.__main__:main" }
"""

INIT = '''"""Package."""

from black_temple._api import survey

__version__ = "1"
"""The version."""

__all__ = ["__version__", "survey"]
'''

API = '''"""API."""


def survey() -> None:
    """Survey."""
'''


def make_repo(tmp_path: Path, files: dict[str, str] | None = None) -> Path:
    base = {
        "pyproject.toml": PYPROJECT,
        "src/black_temple/__init__.py": INIT,
        "src/black_temple/_api.py": API,
        "tests/test_x.py": "",
    }
    for rel, text in {**base, **(files or {})}.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def codes(root: Path) -> list[str]:
    return [f"{v.code}:{v.path}" for v in cc.check(root)]


def test_clean_package_passes(tmp_path: Path) -> None:
    assert cc.check(make_repo(tmp_path)) == []


def test_c1_print_and_std_streams_outside_the_helpers(tmp_path: Path) -> None:
    root = make_repo(
        tmp_path,
        {
            "src/black_temple/_a.py": "import sys\nprint(1)\nsys.stdout.write('x')\n",
            "src/black_temple/_b.py": "from sys import stderr\n",
            "src/black_temple/_console.py": "import sys\nprint(1)\nsys.stderr.write('x')\n",
        },
    )
    assert codes(root) == ["C1:src/black_temple/_a.py"] * 2 + ["C1:src/black_temple/_b.py"]


def test_c1_sees_through_aliases_and_original_streams(tmp_path: Path) -> None:
    root = make_repo(
        tmp_path,
        {
            "src/black_temple/_a.py": (
                "import sys as s\ns.stdout.write('x')\nsys.__stderr__\nfrom sys import __stdout__\n"
            )
        },
    )
    assert codes(root) == ["C1:src/black_temple/_a.py"] * 3


@pytest.mark.parametrize(
    "source",
    [
        "import subprocess\n",
        "from subprocess import run\n",
        "import multiprocessing.pool\n",
        "import tempfile\n",
        "import os\nos.remove('x')\n",
        "import os\nos.system('true')\n",
        "import os\nos.execv('x', [])\n",
        "import os\nos.kill(1, 9)\n",
        "from os import remove\n",
        "from os import system\n",
        "from shutil import rmtree\n",
        "import shutil\nshutil.move('a', 'b')\n",
        "import os\nos.replace('a', 'b')\n",
        "from pathlib import Path\nPath('x').write_text('y')\n",
        "import shutil\nshutil.rmtree('x')\n",
        "open('x', 'w')\n",
        "open('x', mode='ab')\n",
        "open(file='x', mode='w')\n",
        "import io\nio.open('x', 'w')\n",
        "import os\nos.fdopen(3, 'w')\n",
        "from pathlib import Path\nPath('x').open('r+')\n",
        "from pathlib import Path\nPath('x').open(mode='w')\n",
    ],
)
def test_c2_starting_a_program_or_changing_the_setup_under_test(
    tmp_path: Path, source: str
) -> None:
    root = make_repo(tmp_path, {"src/black_temple/_x.py": source})
    assert codes(root) == ["C2:src/black_temple/_x.py"]


def test_c2_allows_reading_and_lookalikes(tmp_path: Path) -> None:
    source = (
        "import os\nimport platform\nimport shutil\nimport tarfile\nfrom pathlib import Path\n"
        "open('x')\nopen('x', 'rb')\nPath('x').open(encoding='utf-8')\nPath('x').read_text()\n"
        "shutil.which('git')\nshutil.disk_usage('/')\nos.access('x', os.W_OK)\n"
        "'a'.replace('a', 'b')\n[1].remove(1)\nplatform.system()\n"
        "tarfile.open('archive.tar')\nos.open('data.txt', os.O_RDONLY)\n"
    )
    root = make_repo(tmp_path, {"src/black_temple/_x.py": source})
    assert cc.check(root) == []


WORKSPACE_SOURCE = (
    "import os\nimport shutil\nimport tempfile\n"
    "base = tempfile.mkdtemp()\nshutil.copytree('repo', base)\nos.makedirs(base)\n"
    "shutil.rmtree(base)\nopen('x', 'w')\n"
)


def test_c2_the_runner_starts_programs_and_the_owners_change_files(tmp_path: Path) -> None:
    root = make_repo(
        tmp_path,
        {
            "src/black_temple/_exec.py": "import subprocess\n\ndef f(p):\n    p.kill()\n",
            "src/black_temple/_output.py": "from pathlib import Path\nPath('x').write_text('y')\n",
            "src/black_temple/_output/files.py": "import tempfile\nopen('x', 'w')\n",
            "src/black_temple/_workspace.py": WORKSPACE_SOURCE,
            "src/black_temple/_workspace/copy.py": "from shutil import copytree, rmtree\n",
        },
    )
    assert cc.check(root) == []


@pytest.mark.parametrize("module", ["_trial.py", "_runner/claude_code.py", "_record.py"])
def test_c2_the_disposable_copy_is_made_only_by_the_workspace(tmp_path: Path, module: str) -> None:
    root = make_repo(tmp_path, {f"src/black_temple/{module}": WORKSPACE_SOURCE})
    assert [v.message for v in cc.check(root)] == [
        "import of 'tempfile'",
        "call of .copytree()",
        "call of .makedirs()",
        "call of .rmtree()",
        "open() in a writing mode",
    ]


def test_c2_the_exemptions_do_not_cross(tmp_path: Path) -> None:
    root = make_repo(
        tmp_path,
        {
            "src/black_temple/_exec.py": "open('x', 'w')\n",
            "src/black_temple/_output.py": "import subprocess\n\ndef f(p):\n    p.kill()\n",
            "src/black_temple/_workspace.py": "import subprocess\n",
        },
    )
    assert codes(root) == (
        ["C2:src/black_temple/_exec.py"]
        + ["C2:src/black_temple/_output.py"] * 2
        + ["C2:src/black_temple/_workspace.py"]
    )


@pytest.mark.parametrize(
    "source",
    [
        "import socket\n",
        "from urllib import request\n",
        "import http.client\n",
        "import requests\n",
        "import xmlrpc.client\n",
        "import socketserver\n",
    ],
)
def test_c3_network_imports(tmp_path: Path, source: str) -> None:
    root = make_repo(tmp_path, {"src/black_temple/_x.py": source})
    assert codes(root) == ["C3:src/black_temple/_x.py"]


@pytest.mark.parametrize(
    "module",
    [
        "_checks/network.py",  # the former exemption
        "_checks/network/tcp.py",
        "_exec.py",
        "_runner/claude_code.py",
        "_betray/connector.py",
    ],
)
def test_c3_has_no_exempt_module(tmp_path: Path, module: str) -> None:
    root = make_repo(tmp_path, {f"src/black_temple/{module}": "import socket\nimport ssl\n"})
    assert codes(root) == [f"C3:src/black_temple/{module}"] * 2


def test_c3_allows_harmless_neighbours(tmp_path: Path) -> None:
    root = make_repo(
        tmp_path, {"src/black_temple/_x.py": "import urllib.parse\nfrom http import HTTPStatus\n"}
    )
    assert cc.check(root) == []


def test_c4_public_modules_need_an_entry_point(tmp_path: Path) -> None:
    root = make_repo(
        tmp_path,
        {
            "src/black_temple/helpers.py": "",
            "src/black_temple/__main__.py": "",
            "src/black_temple/public_pkg/__init__.py": "",
            "src/black_temple/_private_pkg/__init__.py": "",
        },
    )
    assert codes(root) == ["C4:src/black_temple/helpers.py", "C4:src/black_temple/public_pkg"]


def test_c4_entry_point_functions_stay_short(tmp_path: Path) -> None:
    long_body = "".join(f"    x{i} = {i}\n" for i in range(cc.ENTRY_POINT_MAX_LINES))
    root = make_repo(
        tmp_path,
        {
            "src/black_temple/__main__.py": f"def main() -> None:\n{long_body}",
            "src/black_temple/_logic.py": f"def long() -> None:\n{long_body}",
        },
    )
    assert codes(root) == ["C4:src/black_temple/__main__.py"]


def test_c4_entry_point_packages(tmp_path: Path) -> None:
    long_body = "".join(f"    x{i} = {i}\n" for i in range(cc.ENTRY_POINT_MAX_LINES))
    pyproject = PYPROJECT.replace("black_temple.__main__:main", "black_temple.cli:main")
    root = make_repo(
        tmp_path,
        {
            "pyproject.toml": pyproject,
            "src/black_temple/cli/__init__.py": f"def main() -> None:\n{long_body}",
        },
    )
    assert [v.message.split(" is ")[0] for v in cc.check(root)] == ["entry-point function main()"]


def test_c5_test_files_outside_tests(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {"tools/test_tool.py": "", "conftest.py": "", "src/a_test.py": ""})
    assert sorted(codes(root)) == ["C5:conftest.py", "C5:src/a_test.py", "C5:tools/test_tool.py"]


def test_c6_version_constants_only_in_the_registry(tmp_path: Path) -> None:
    root = make_repo(
        tmp_path,
        {
            "src/black_temple/_versions.py": "RECORD_FORMAT_VERSION = 1\n",
            "src/black_temple/_experiment.py": "SPEC_VERSION: int = 1\n__version__ = 'x'\n",
            "src/black_temple/_other.py": (
                "A_VERSION, B = 1, 2\nif True:\n    C_VERSION = 3\nCACHE[SPEC_VERSION] = 1\n"
                "try:\n    pass\nexcept ImportError:\n    D_VERSION = 4\n"
                "def f() -> None:\n    LOCAL_VERSION = 5\n"
            ),
        },
    )
    assert sorted(v.message.split()[0] for v in cc.check(root)) == [
        "A_VERSION",
        "C_VERSION",
        "D_VERSION",
        "SPEC_VERSION",
    ]


def test_c7_missing_all(tmp_path: Path) -> None:
    root = make_repo(tmp_path, {"src/black_temple/__init__.py": '"""Package."""\n'})
    assert codes(root) == ["C7:src/black_temple/__init__.py"]


def test_c7_undefined_and_undocumented_names(tmp_path: Path) -> None:
    init = (
        '"""P."""\nfrom black_temple._api import survey\n\nVALUE = 1\n\n'
        "def f() -> None:\n    pass\n\n"
        '__all__ = ["VALUE", "f", "survey", "ghost"]\n'
    )
    root = make_repo(
        tmp_path,
        {
            "src/black_temple/__init__.py": init,
            "src/black_temple/_api.py": "def survey() -> None:\n    pass\n",
        },
    )
    messages = sorted(v.message for v in cc.check(root))
    assert messages == [
        "'VALUE' has no docstring",
        "'f' has no docstring",
        "'ghost' is in __all__ but not defined",
        "'survey' has no docstring",
    ]


def test_c7_accepts_an_imported_module(tmp_path: Path) -> None:
    init = (
        INIT.replace('"survey"]', '"mutate", "survey"]') + "import black_temple._mutate as mutate\n"
    )
    root = make_repo(tmp_path, {"src/black_temple/__init__.py": init})
    assert cc.check(root) == []


def test_entry_points_are_read_from_pyproject(tmp_path: Path) -> None:
    assert cc.declared_entry_points(make_repo(tmp_path)) == {"__main__"}


def test_the_documented_guarded_modules_match_the_checker() -> None:
    text = (
        repo_root() / ".claude/skills/black-temple-development/references/architecture.md"
    ).read_text(encoding="utf-8")
    line = next(line for line in text.splitlines() if line.startswith("The guarded modules"))
    paragraph = text[text.index(line) :].split("\n\n")[0]
    assert set(re.findall(r"`([\w/]+\.py)`", paragraph)) == {
        cc.EXEC_MODULE,
        cc.OUTPUT_MODULE,
        cc.WORKSPACE_MODULE,
    }


def test_the_repository_itself_passes() -> None:
    assert cc.check(repo_root()) == []
