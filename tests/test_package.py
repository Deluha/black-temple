"""The installed package: version, typing marker and public names."""

from importlib.metadata import version
from importlib.resources import files

import black_temple


def test_version_comes_from_the_distribution_metadata() -> None:
    assert black_temple.__version__ == version("black-temple")


def test_package_ships_the_typing_marker() -> None:
    assert files("black_temple").joinpath("py.typed").is_file()


def test_public_names_are_declared_and_present() -> None:
    for name in black_temple.__all__:
        assert hasattr(black_temple, name)
