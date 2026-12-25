"""Reusable reader widgets: view, transparent frame, title bar, search bar."""

from typing import Dict, Optional

from PySide6.QtCore import QEvent, QPoint, QRect, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QTextDocument
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextBrowser,
    QWidget,
)

from ..models import (
    DEFAULT_WHEEL_SCROLL_LINES,
    WHEEL_SCROLL_LINES_MAX,
    WHEEL_SCROLL_LINES_MIN,
)
from ..style import wrap_html_with_style
from ..text_search import SCOPE_BOOK, SCOPE_CHAPTER  # noqa: F401  (re-export)


WHEEL_NOTCH_DELTA = 120.0


def _style_value(style, key: str, default):
    if isinstance(style, dict):
        return style.get(key, default)
    return getattr(style, key, default)


def measure_line_height(style) -> float:
    """Measure one rendered body line's height for the current text style."""
    document = QTextDocument()
    document.setDocumentMargin(0)
    document.setHtml(
        wrap_html_with_style("<div>测试行文字 line height test</div>", style)
    )
    return max(1.0, float(document.size().height()))


def wheel_scroll_pixels(
    angle_delta_y: int, lines: int, line_height_px: float
) -> int:
    """Return signed scrollbar pixels for one vertical wheel delta.

    A standard mouse notch is 120 angle units; positive delta is wheel-up, so
    wheel-down returns a positive amount to add to the scrollbar value.
    High-resolution wheel deltas are proportional.
    """
    if angle_delta_y == 0 or lines <= 0 or line_height_px <= 0:
        return 0
    try:
        line_count = int(lines)
    except (TypeError, ValueError):
        line_count = DEFAULT_WHEEL_SCROLL_LINES
    line_count = max(
        WHEEL_SCROLL_LINES_MIN, min(WHEEL_SCROLL_LINES_MAX, line_count)
    )
    notches = float(angle_delta_y) / WHEEL_NOTCH_DELTA
    return int(round(-notches * line_count * float(line_height_px)))


class ReaderTextBrowser(QTextBrowser):
    """Text browser whose vertical wheel scrolls a fixed number of lines."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._wheel_scroll_lines = DEFAULT_WHEEL_SCROLL_LINES
        self._wheel_line_height_px = 0.0

    def set_wheel_scroll_config(self, lines: int, line_height_px: float) -> None:
        try:
            line_count = int(lines)
        except (TypeError, ValueError):
            line_count = DEFAULT_WHEEL_SCROLL_LINES
        self._wheel_scroll_lines = max(
            WHEEL_SCROLL_LINES_MIN,
            min(WHEEL_SCROLL_LINES_MAX, line_count),
        )
        try:
            self._wheel_line_height_px = max(0.0, float(line_height_px))
        except (TypeError, ValueError):
            self._wheel_line_height_px = 0.0

    @property
    def wheel_scroll_lines(self) -> int:
        return self._wheel_scroll_lines

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta()
        has_modifier = bool(
            event.modifiers()
            & (Qt.ControlModifier | Qt.ShiftModifier | Qt.AltModifier)
        )
        if (
            not event.pixelDelta().isNull()
            or has_modifier
            or delta.x() != 0
            or delta.y() == 0
            or self._wheel_line_height_px <= 0.0
        ):
            super().wheelEvent(event)
            return
        pixels = wheel_scroll_pixels(
            delta.y(), self._wheel_scroll_lines, self._wheel_line_height_px
        )
        bar = self.verticalScrollBar()
        bar.setValue(bar.value() + pixels)
        event.accept()


class QtReaderView:
    def __init__(self, parent: Optional[QWidget] = None):
        self.widget = ReaderTextBrowser(parent)
        # Reading inset: Qt's rich-text engine ignores `body { padding }`,
        # so the breathing room around the text comes from the document
        # margin instead of the CSS.
        self.widget.document().setDocumentMargin(14)
        self._inner_html = ""

    def set_content(self, inner_html: str) -> None:
        self._inner_html = inner_html
        # Don't render style here; let apply_style do it
        self.widget.setHtml(inner_html)

    def apply_style(self, style) -> None:
        # Save scroll position before changing HTML
        scrollbar = self.widget.verticalScrollBar()
        scroll_pos = scrollbar.value()

        lines = _style_value(
            style, "wheel_scroll_lines", DEFAULT_WHEEL_SCROLL_LINES
        )
        self.widget.set_wheel_scroll_config(lines, measure_line_height(style))

        html = wrap_html_with_style(self._inner_html, style)
        self.widget.setHtml(html)

        # Restore scroll position
        scrollbar.setValue(scroll_pos)

class _ResizeHandle(QWidget):
    """Invisible border strip that starts/continues a frameless resize."""

    def __init__(self, frame: "TransparentFrame", edge: str, cursor_shape):
        super().__init__(frame)
        self._frame = frame
        self._edge = edge
        self.setObjectName(f"resizeHandle_{edge}")
        self.setCursor(cursor_shape)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAutoFillBackground(False)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._frame.begin_resize(self._edge, event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._frame.is_resizing():
            self._frame.update_resize(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._frame.is_resizing():
            self._frame.end_resize()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:
        # Border strips must not block the reader's wheel scrolling.
        self._frame.forward_wheel_event(event)


class TransparentFrame(QWidget):
    """A widget that draws a semi-transparent background with resize support."""

    EDGE_SIZE = 12  # Pixels from each edge that trigger resize

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._opacity = 1.0  # 0.0 to 1.0
        self._bg_color = QColor(255, 255, 255)
        self._text_browser: Optional[QTextBrowser] = None
        self._resize_edge: Optional[str] = None
        self._resize_start_pos: Optional[QPoint] = None
        self._resize_start_geometry: Optional[QRect] = None
        self._edge_handles: Dict[str, _ResizeHandle] = {}
        self.setMouseTracking(True)
        self._create_edge_handles()

    def _create_edge_handles(self) -> None:
        specs = {
            "top": Qt.SizeVerCursor,
            "bottom": Qt.SizeVerCursor,
            "left": Qt.SizeHorCursor,
            "right": Qt.SizeHorCursor,
            "topleft": Qt.SizeFDiagCursor,
            "topright": Qt.SizeBDiagCursor,
            "bottomleft": Qt.SizeBDiagCursor,
            "bottomright": Qt.SizeFDiagCursor,
        }
        for edge, cursor in specs.items():
            handle = _ResizeHandle(self, edge, cursor)
            self._edge_handles[edge] = handle
            handle.show()
        self._sync_edge_handles()

    def _sync_edge_handles(self) -> None:
        if not self._edge_handles:
            return
        width, height = self.width(), self.height()
        if width < 2 or height < 2:
            for handle in self._edge_handles.values():
                handle.hide()
            return
        edge = max(1, min(self.EDGE_SIZE, width // 2, height // 2))
        geometry = {
            "top": QRect(edge, 0, width - 2 * edge, edge),
            "bottom": QRect(edge, height - edge, width - 2 * edge, edge),
            "left": QRect(0, edge, edge, height - 2 * edge),
            "right": QRect(width - edge, edge, edge, height - 2 * edge),
            "topleft": QRect(0, 0, edge, edge),
            "topright": QRect(width - edge, 0, edge, edge),
            "bottomleft": QRect(0, height - edge, edge, edge),
            "bottomright": QRect(width - edge, height - edge, edge, edge),
        }
        for name, handle in self._edge_handles.items():
            handle.setGeometry(geometry[name])
            handle.show()

    def _raise_edge_handles(self) -> None:
        for handle in self._edge_handles.values():
            handle.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_edge_handles()
        self._raise_edge_handles()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_edge_handles()
        self._raise_edge_handles()

    def childEvent(self, event) -> None:
        super().childEvent(event)
        if event.type() == QEvent.ChildAdded:
            child = event.child()
            if child is not None and child not in self._edge_handles.values():
                self._raise_edge_handles()

    def set_text_browser(self, browser: QTextBrowser) -> None:
        """Set the text browser to forward wheel events to."""
        self._text_browser = browser

    def set_opacity(self, opacity: float) -> None:
        self._opacity = max(0.001, min(1.0, opacity))
        self.repaint()

    def set_bg_color(self, color: QColor) -> None:
        self._bg_color = color
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        color = QColor(self._bg_color)
        color.setAlphaF(self._opacity)
        painter.fillRect(self.rect(), QBrush(color))

    def wheelEvent(self, event) -> None:
        """Forward wheel events to the text browser for scrolling."""
        self.forward_wheel_event(event)

    def forward_wheel_event(self, event) -> None:
        if self._text_browser is not None:
            self._text_browser.wheelEvent(event)
        else:
            event.ignore()

    def _get_edge(self, pos: QPoint) -> Optional[str]:
        """Detect which edge the mouse is near."""
        rect = self.rect()
        x, y = pos.x(), pos.y()
        edge = ""

        if y < self.EDGE_SIZE:
            edge += "top"
        elif y > rect.height() - self.EDGE_SIZE:
            edge += "bottom"

        if x < self.EDGE_SIZE:
            edge += "left"
        elif x > rect.width() - self.EDGE_SIZE:
            edge += "right"

        return edge if edge else None

    def begin_resize(self, edge: str, global_pos: QPoint) -> None:
        self._resize_edge = edge
        self._resize_start_pos = QPoint(global_pos)
        self._resize_start_geometry = QRect(self.window().geometry())

    def is_resizing(self) -> bool:
        return bool(
            self._resize_edge
            and self._resize_start_pos is not None
            and self._resize_start_geometry is not None
        )

    def update_resize(self, global_pos: QPoint) -> None:
        if not self.is_resizing():
            return
        delta = global_pos - self._resize_start_pos
        geo = QRect(self._resize_start_geometry)
        min_w, min_h = 200, 100

        if "right" in self._resize_edge:
            geo.setWidth(
                max(min_w, self._resize_start_geometry.width() + delta.x())
            )
        if "bottom" in self._resize_edge:
            geo.setHeight(
                max(min_h, self._resize_start_geometry.height() + delta.y())
            )
        if "left" in self._resize_edge:
            new_left = self._resize_start_geometry.left() + delta.x()
            new_width = self._resize_start_geometry.width() - delta.x()
            if new_width >= min_w:
                geo.setLeft(new_left)
        if "top" in self._resize_edge:
            new_top = self._resize_start_geometry.top() + delta.y()
            new_height = self._resize_start_geometry.height() - delta.y()
            if new_height >= min_h:
                geo.setTop(new_top)

        self.window().setGeometry(geo)

    def end_resize(self) -> None:
        self._resize_edge = None
        self._resize_start_pos = None
        self._resize_start_geometry = None

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            edge = self._get_edge(event.position().toPoint())
            if edge:
                self.begin_resize(edge, event.globalPosition().toPoint())
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self.is_resizing():
            self.update_resize(event.globalPosition().toPoint())
            event.accept()
            return
        # Update cursor based on edge
        edge = self._get_edge(event.position().toPoint())
        if edge in ("top", "bottom"):
            self.setCursor(Qt.SizeVerCursor)
        elif edge in ("left", "right"):
            self.setCursor(Qt.SizeHorCursor)
        elif edge in ("topleft", "bottomright"):
            self.setCursor(Qt.SizeFDiagCursor)
        elif edge in ("topright", "bottomleft"):
            self.setCursor(Qt.SizeBDiagCursor)
        else:
            self.setCursor(Qt.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self.end_resize()
        super().mouseReleaseEvent(event)

class TitleBar(QWidget):
    """Simple custom title bar for frameless window."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("titleBar")
        self.setFixedHeight(30)
        self._drag_pos: Optional[QPoint] = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 5, 0)
        layout.setSpacing(5)

        # Book name (bold) — progress lives in the muted status label
        self.title_label = QLabel("Reader")
        # Labels are decoration only: let mouse events hit the TitleBar so
        # dragging works over the rich-text book name and the status too.
        self.title_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.title_label)
        layout.addStretch()

        self.status_label = QLabel("")
        self.status_label.setObjectName("titleStatus")
        self.status_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.status_label)

        # Minimize button
        self.min_btn = QPushButton("─")
        self.min_btn.setFixedSize(30, 24)
        self.min_btn.setStyleSheet(
            "QPushButton { border: none; background: transparent; } "
            "QPushButton:hover { background: #ddd; }"
        )
        self.min_btn.clicked.connect(lambda: self.window().showMinimized())
        layout.addWidget(self.min_btn)

        # Close button
        self.close_btn = QPushButton("×")
        self.close_btn.setFixedSize(30, 24)
        self.close_btn.setStyleSheet(
            "QPushButton { border: none; background: transparent; font-size: 16px; } "
            "QPushButton:hover { background: #e81123; color: white; }"
        )
        self.close_btn.clicked.connect(lambda: self.window().close())
        layout.addWidget(self.close_btn)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.window().pos()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and event.buttons() == Qt.LeftButton:
            self.window().move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None

class SearchBar(QWidget):
    """Bottom search bar: query input, scope toggle, counter and nav buttons."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("searchBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(6)

        self._query_edit = QLineEdit()
        self._query_edit.setPlaceholderText("查找…")
        layout.addWidget(self._query_edit, stretch=1)

        self._scope_combo = QComboBox()
        self._scope_combo.addItem("当前章节", SCOPE_CHAPTER)
        self._scope_combo.addItem("全书", SCOPE_BOOK)
        layout.addWidget(self._scope_combo)

        self._count_label = QLabel("0/0")
        layout.addWidget(self._count_label)

        self._prev_btn = QPushButton("‹")
        self._prev_btn.setToolTip("上一个匹配（Shift+Enter / Shift+F3）")
        layout.addWidget(self._prev_btn)

        self._next_btn = QPushButton("›")
        self._next_btn.setToolTip("下一个匹配（Enter / F3）")
        layout.addWidget(self._next_btn)

        # Same frameless style as the TitleBar close button
        self._close_btn = QPushButton("×")
        self._close_btn.setToolTip("关闭搜索并清除高亮（Esc）")
        layout.addWidget(self._close_btn)

    def query(self) -> str:
        """Return the current query text."""
        return self._query_edit.text()

    def scope(self) -> str:
        """Return the selected scope (SCOPE_CHAPTER or SCOPE_BOOK)."""
        data = self._scope_combo.currentData()
        return SCOPE_CHAPTER if data is None else str(data)

    def set_count(self, current: int, total: int, hint: str = "") -> None:
        """Update the match counter label ("0/0" when there are no matches)."""
        text = f"{current}/{total}" if total > 0 else "0/0"
        if hint:
            text += hint
        self._count_label.setText(text)
