"""Single source of the running app's version.

pyproject.toml is not readable inside a PyInstaller onefile bundle, so the
frozen exe learns its own version from this constant. The release bump commit
updates this file and pyproject.toml together;
tests/test_app_version.py fails if they drift apart.
"""

APP_VERSION = "0.4.7"
