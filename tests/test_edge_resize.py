"""Frameless window resizing: a 12px border hit area over all child widgets."""

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent, QWheelEvent  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.ui.widgets import TransparentFrame  # noqa: E402


class _EdgeHost(QWidget):
    """Minimal frameless window shaped like MainWindow's reader area."""

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.frame = TransparentFrame()
        layout.addWidget(self.frame)
        frame_layout = QVBoxLayout(self.frame)
        frame_layout.setContentsMargins(1, 1, 1, 1)
        self.content = QTextBrowser()
        frame_layout.addWidget(self.content)
        self.frame.set_text_browser(self.content)


def _mouse_event(kind, local, global_pos, button, buttons):
    return QMouseEvent(
        kind,
        QPointF(local),
        QPointF(global_pos),
        QPointF(global_pos),
        button,
        buttons,
        Qt.NoModifier,
    )


@pytest.fixture
def edge_host():
    app = QApplication.instance() or QApplication([])
    host = _EdgeHost()
    host.resize(400, 300)
    host.move(100, 100)
    host.show()
    app.processEvents()
    yield host, app
    host.close()
    app.processEvents()


def _handle(host, edge):
    handle = host.frame.findChild(QWidget, f"resizeHandle_{edge}")
    assert handle is not None, f"missing resize handle {edge}"
    assert handle.isVisible()
    return handle


def test_border_handles_cover_12px_over_child_content(edge_host):
    host, _app = edge_host
    left = _handle(host, "left")
    assert TransparentFrame.EDGE_SIZE == 12
    assert left.geometry().x() == 0
    assert left.geometry().width() == 12

    # The handle must win the hit test over the text browser inside the border.
    assert host.frame.childAt(QPoint(3, host.frame.height() // 2)) is left
    inner = host.frame.childAt(QPoint(80, host.frame.height() // 2))
    assert inner is not left
    assert inner is host.content or host.content.isAncestorOf(inner)

    # Corners select the diagonal cursor.
    corner = _handle(host, "topleft")
    assert corner.cursor().shape() == Qt.SizeFDiagCursor
    assert _handle(host, "right").cursor().shape() == Qt.SizeHorCursor


def test_dragging_left_border_handle_resizes_window(edge_host):
    host, app = edge_host
    start = host.geometry()
    handle = _handle(host, "left")
    local = QPoint(2, handle.height() // 2)
    global_pos = handle.mapToGlobal(local)

    app.sendEvent(
        handle,
        _mouse_event(
            QEvent.MouseButtonPress,
            local,
            global_pos,
            Qt.LeftButton,
            Qt.LeftButton,
        ),
    )
    move_local = QPoint(local.x() - 30, local.y())
    move_global = global_pos + QPoint(-30, 0)
    app.sendEvent(
        handle,
        _mouse_event(
            QEvent.MouseMove,
            move_local,
            move_global,
            Qt.NoButton,
            Qt.LeftButton,
        ),
    )
    app.sendEvent(
        handle,
        _mouse_event(
            QEvent.MouseButtonRelease,
            move_local,
            move_global,
            Qt.LeftButton,
            Qt.NoButton,
        ),
    )
    app.processEvents()

    geo = host.geometry()
    assert geo.width() == start.width() + 30
    assert geo.x() == start.x() - 30
    assert geo.height() == start.height()


def test_wheel_over_border_handle_still_scrolls_reader(edge_host):
    host, app = edge_host
    host.content.setHtml(
        "<html><body>" + ("line<br/>" * 300) + "</body></html>"
    )
    app.processEvents()
    bar = host.content.verticalScrollBar()
    assert bar.maximum() > 500
    bar.setValue(500)
    app.processEvents()

    handle = _handle(host, "left")
    local = QPointF(2, handle.height() / 2)
    global_pos = QPointF(handle.mapToGlobal(QPoint(2, handle.height() // 2)))
    event = QWheelEvent(
        local,
        global_pos,
        QPoint(0, 0),
        QPoint(0, -120),
        Qt.NoButton,
        Qt.NoModifier,
        Qt.NoScrollPhase,
        False,
    )
    app.sendEvent(handle, event)
    app.processEvents()
    assert bar.value() > 500
