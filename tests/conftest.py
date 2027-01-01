"""Shared test configuration: Hypothesis profiles, and the fixtures of several test files."""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from hypothesis import HealthCheck, settings

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from types import ModuleType

settings.register_profile("dev", max_examples=100)
settings.register_profile(
    "ci",
    max_examples=300,
    derandomize=True,
    deadline=None,
    database=None,
    print_blob=True,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "dev"))


@pytest.fixture(scope="module")
def hook(request: pytest.FixtureRequest) -> Iterator[ModuleType]:
    """Load the Claude Code hook script the test module names in ``HOOK``."""
    path: Path = request.module.HOOK
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))  # the hook imports its sibling module, as when run
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.path.remove(str(path.parent))


@pytest.fixture
def marker(
    hook: ModuleType, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Keep the hooks' edit marker out of the real temporary directory; return it for ``s1``."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path_factory.mktemp("temp")))
    marker: Path = hook.edit_marker({"session_id": "s1"})
    return marker


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """Make the directory that holds a setup; ``..`` is the test's own as well."""
    path = tmp_path.resolve() / "root"
    path.mkdir()
    return path


@pytest.fixture
def link(root: Path) -> Callable[[str, str], None]:
    """Make a symbolic link below the root; skip where the system does not allow it."""

    def make(path: str, target: str) -> None:
        place = root / path
        place.parent.mkdir(parents=True, exist_ok=True)
        try:
            # As a path, because Windows follows no link whose target is written with "/".
            place.symlink_to(Path(target), target_is_directory=(place.parent / target).is_dir())
        except OSError:
            pytest.skip("symbolic links cannot be made here")

    return make


@pytest.fixture
def write(root: Path) -> Callable[[dict[str, str]], None]:
    """Write files below the root, given as path and text."""

    def make(files: dict[str, str]) -> None:
        for path, text in files.items():
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text, encoding="utf-8")

    return make


@pytest.fixture
def check_linear() -> Callable[..., None]:
    """Fail unless work on ``make(size)`` takes linear time: ``check_linear(work, make, size)``."""

    def seconds(work: Callable[[Any], object], given: object) -> float:
        start = time.process_time()  # leaves out what else is running
        work(given)
        return time.process_time() - start

    def check(
        work: Callable[[Any], object], make: Callable[[int], object], size: int, limit: float = 10
    ) -> None:
        # A slow machine, or a run that measures coverage, may need longer than the limit. Then the
        # growth decides: from a quarter of the size, linear work takes 4 times as long, and
        # quadratic work 16 times.
        whole = seconds(work, make(size))
        if whole >= limit:
            quarter = seconds(work, make(size // 4))
            assert whole < 9 * quarter, f"{whole:.1f} s, and {quarter:.1f} s for a quarter"

    return check
