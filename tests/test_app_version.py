"""APP_VERSION must stay in sync with pyproject.toml at dev time.

pyproject.toml is not readable inside a PyInstaller onefile bundle, so the
frozen exe learns its own version from src/app_version.py. The release bump
commit updates both together; this test fails if they drift apart.
"""

import tomllib
from pathlib import Path

import pytest

from src.app_version import APP_VERSION  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_app_version_matches_pyproject():
    pyproject = REPO_ROOT / "pyproject.toml"
    if not pyproject.exists():
        pytest.skip("frozen bundle: pyproject.toml is not shipped")
    with pyproject.open("rb") as f:
        data = tomllib.load(f)
    assert APP_VERSION == data["project"]["version"], (
        "src/app_version.py and pyproject.toml drifted apart — bump both together"
    )


def test_app_version_is_release_style():
    """Releases are numeric triples (optionally v-prefixed tags upstream)."""
    parts = APP_VERSION.split(".")
    assert len(parts) == 3
    assert all(p.isdigit() for p in parts), APP_VERSION
