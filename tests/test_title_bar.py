"""Title-bar regression guards for the reader chrome.

The frameless title bar used to crowd its top-right corner with a 📌
(bookmark list) button and a 顶 (always-on-top) button. Both actions already
have keyboard shortcuts (Ctrl+Shift+T / Ctrl+Y), so the buttons were removed
to keep the floating window low-profile for reading at work. These tests keep
the buttons from sneaking back in.
"""

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

from src.ui.widgets import TitleBar  # noqa: E402


def test_title_bar_has_no_pin_or_top_buttons():
    """No 顶 / 📌 buttons in the title bar; shortcuts cover both actions."""
    _app = QApplication.instance() or QApplication([])
    bar = TitleBar()
    texts = [btn.text() for btn in bar.findChildren(QPushButton)]
    assert "顶" not in texts, "顶 removed; always-on-top stays on Ctrl+Y"
    assert "📌" not in texts, "📌 removed; bookmark list stays on Ctrl+Shift+T"
    assert not hasattr(bar, "pin_btn")
    assert not hasattr(bar, "bookmark_btn")
