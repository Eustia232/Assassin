"""Reusable reader widgets: view, transparent frame, title bar, search bar."""

from typing import Optional

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QBrush, QColor, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextBrowser,
    QWidget,
)

from ..style import wrap_html_with_style
from ..text_search import SCOPE_BOOK, SCOPE_CHAPTER  # noqa: F401  (re-export)


class QtReaderView:
    def __init__(self, parent: Optional[QWidget] = None):
        self.widget = QTextBrowser(parent)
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

        html = wrap_html_with_style(self._inner_html, style)
        self.widget.setHtml(html)

        # Restore scroll position
        scrollbar.setValue(scroll_pos)

class TransparentFrame(QWidget):
    """A widget that draws a semi-transparent background with resize support."""

    EDGE_SIZE = 8  # Pixels from edge to trigger resize

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._opacity = 1.0  # 0.0 to 1.0
        self._bg_color = QColor(255, 255, 255)
        self._text_browser: Optional[QTextBrowser] = None
        self._resize_edge: Optional[str] = None
        self._resize_start_pos: Optional[QPoint] = None
        self._resize_start_geometry: Optional[QRect] = None
        self.setMouseTracking(True)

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
        if self._text_browser:
            self._text_browser.wheelEvent(event)
        else:
            super().wheelEvent(event)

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

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            edge = self._get_edge(event.position().toPoint())
            if edge:
                self._resize_edge = edge
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_geometry = self.window().geometry()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._resize_edge and self._resize_start_pos and self._resize_start_geometry:
            # Resizing
            delta = event.globalPosition().toPoint() - self._resize_start_pos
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
            event.accept()
        else:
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
        self._resize_edge = None
        self._resize_start_pos = None
        self._resize_start_geometry = None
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
        layout.addWidget(self.title_label)
        layout.addStretch()

        self.status_label = QLabel("")
        self.status_label.setObjectName("titleStatus")
        layout.addWidget(self.status_label)

        # Always-on-top button
        self.pin_btn = QPushButton("顶")
        self.pin_btn.setFixedSize(30, 24)
        self.pin_btn.setStyleSheet(
            "QPushButton { border: none; background: transparent; } "
            "QPushButton:hover { background: #ddd; }"
        )
        layout.addWidget(self.pin_btn)

        # Bookmark list button (same style as the minimize button)
        self.bookmark_btn = QPushButton("📌")
        self.bookmark_btn.setFixedSize(30, 24)
        self.bookmark_btn.setStyleSheet(
            "QPushButton { border: none; background: transparent; } "
            "QPushButton:hover { background: #ddd; }"
        )
        layout.addWidget(self.bookmark_btn)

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

