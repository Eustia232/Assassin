"""Import-surface tests for the src.ui package split.

The gui.py -> src.ui/ split must keep every public name importable from the
old locations (src.gui shim) and expose them from the new package, so
main.py and existing tests keep working unchanged.
"""

import pytest

pytest.importorskip("PySide6.QtWidgets")

from src import gui  # noqa: E402
from src.ui import dialogs as ui_dialogs  # noqa: E402
from src.ui import main_window as ui_main_window  # noqa: E402
from src.ui import widgets as ui_widgets  # noqa: E402


WIDGET_NAMES = ["QtReaderView", "TransparentFrame", "TitleBar", "SearchBar"]
DIALOG_NAMES = [
    "ChapterListDialog",
    "RuleListDialog",
    "SettingsDialog",
    "AddBookmarkDialog",
    "BookmarkListDialog",
]
ENTRY_NAMES = ["MainWindow", "run_app"]


def test_ui_widgets_expose_public_names():
    for name in WIDGET_NAMES:
        assert hasattr(ui_widgets, name), f"src.ui.widgets missing {name}"


def test_ui_dialogs_expose_public_names():
    for name in DIALOG_NAMES:
        assert hasattr(ui_dialogs, name), f"src.ui.dialogs missing {name}"


def test_ui_main_window_exposes_entry_points():
    for name in ENTRY_NAMES:
        assert hasattr(ui_main_window, name), f"src.ui.main_window missing {name}"


def test_gui_shim_reexports_all_public_names():
    for name in WIDGET_NAMES + DIALOG_NAMES + ENTRY_NAMES:
        assert hasattr(gui, name), f"src.gui shim missing {name}"


def test_main_window_has_reload_chapter_view_helper():
    """The extracted view-reload helper exists on MainWindow."""
    assert hasattr(ui_main_window.MainWindow, "_reload_chapter_view")
