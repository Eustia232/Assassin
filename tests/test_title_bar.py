"""Title-bar regression guards for the reader chrome.

The frameless title bar used to crowd its top-right corner with a 📌
(bookmark list) button and a 顶 (always-on-top) button. Both actions already
have keyboard shortcuts (Ctrl+Shift+T / Ctrl+Y), so the buttons were removed
to keep the floating window low-profile for reading at work. These tests keep
the buttons from sneaking back in.
"""

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QMainWindow, QPushButton  # noqa: E402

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


def test_title_bar_drag_over_labels_moves_window():
    """The rich-text title label must not swallow mouse moves.

    Dragging used to work only on empty title-bar space: the book-name label
    is rich text, and Qt delivered the move events to the label instead of
    the TitleBar, so the window stayed put. A real hit-test at the label's
    point must reach the title bar and move the window.
    """
    app = QApplication.instance() or QApplication([])
    window = QMainWindow()
    window.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
    bar = TitleBar()
    window.setCentralWidget(bar)
    window.resize(400, 200)
    window.move(100, 100)
    window.show()
    app.processEvents()
    bar.title_label.setText("<b>A Book</b>")
    bar.status_label.setText("[1/2] 50%")
    app.processEvents()

    delta = QPoint(25, 12)
    for label in (bar.title_label, bar.status_label):
        window.move(100, 100)
        app.processEvents()
        global_point = label.mapToGlobal(label.rect().center())
        receiver = window.childAt(window.mapFromGlobal(global_point))
        local_point = receiver.mapFromGlobal(global_point)

        press = QMouseEvent(
            QEvent.MouseButtonPress,
            QPointF(local_point),
            QPointF(global_point),
            QPointF(global_point),
            Qt.LeftButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        app.sendEvent(receiver, press)
        app.processEvents()

        moved_global = global_point + delta
        move = QMouseEvent(
            QEvent.MouseMove,
            QPointF(receiver.mapFromGlobal(moved_global)),
            QPointF(moved_global),
            QPointF(moved_global),
            Qt.NoButton,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        app.sendEvent(receiver, move)
        app.processEvents()

        release = QMouseEvent(
            QEvent.MouseButtonRelease,
            QPointF(receiver.mapFromGlobal(moved_global)),
            QPointF(moved_global),
            QPointF(moved_global),
            Qt.LeftButton,
            Qt.NoButton,
            Qt.NoModifier,
        )
        app.sendEvent(receiver, release)
        app.processEvents()

        assert window.pos() == QPoint(125, 112), label.text()
    window.close()
