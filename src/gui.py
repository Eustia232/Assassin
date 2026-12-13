"""Backward-compatibility shim: the GUI implementation lives in src.ui now."""

from .ui.dialogs import (
    AddBookmarkDialog,
    BookmarkListDialog,
    ChapterListDialog,
    RuleListDialog,
    SettingsDialog,
)
from .ui.main_window import MainWindow, run_app
from .ui.widgets import QtReaderView, SearchBar, TitleBar, TransparentFrame

__all__ = [
    "AddBookmarkDialog",
    "BookmarkListDialog",
    "ChapterListDialog",
    "MainWindow",
    "QtReaderView",
    "RuleListDialog",
    "SearchBar",
    "SettingsDialog",
    "TitleBar",
    "TransparentFrame",
    "run_app",
]
