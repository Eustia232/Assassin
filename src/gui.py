"""Backward-compatibility shim: the GUI implementation lives in src.ui now."""

from .ui.dialogs import (
    AddBookmarkDialog,
    BookListDialog,
    BookmarkListDialog,
    ChapterListDialog,
    RuleListDialog,
    SettingsDialog,
    StatsDialog,
)
from .ui.main_window import MainWindow, run_app
from .ui.widgets import QtReaderView, SearchBar, TitleBar, TransparentFrame

__all__ = [
    "AddBookmarkDialog",
    "BookListDialog",
    "BookmarkListDialog",
    "ChapterListDialog",
    "MainWindow",
    "QtReaderView",
    "RuleListDialog",
    "SearchBar",
    "SettingsDialog",
    "StatsDialog",
    "TitleBar",
    "TransparentFrame",
    "run_app",
]
