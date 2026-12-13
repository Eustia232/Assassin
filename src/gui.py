from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QTextBrowser,
    QVBoxLayout,
    QPushButton,
    QFileDialog,
    QHBoxLayout,
    QDialog,
    QSystemTrayIcon,
    QMenu,
    QLabel,
    QSpinBox,
    QLineEdit,
    QComboBox,
    QFormLayout,
    QDialogButtonBox,
    QColorDialog,
    QCheckBox,
    QListWidget,
    QListWidgetItem,
    QDoubleSpinBox,
    QMessageBox,
    QSizePolicy,
    QGroupBox,
    QInputDialog,
    QTabWidget,
)
from PySide6.QtGui import (
    QIcon,
    QAction,
    QColor,
    QCursor,
    QShortcut,
    QKeySequence,
    QPainter,
    QBrush,
    QGuiApplication,
)
from PySide6.QtCore import Qt, QTimer, QPoint, QRect

from .reader import ReaderCore, render_chapter_html
from .text_search import TextMatch, find_matches, SCOPE_CHAPTER, SCOPE_BOOK
from .settings_store import SettingsStore
from .settings_controller import SettingsController
from .style import wrap_html_with_style
from .hotkey_manager import HotkeyManager
from .reading_state import ReadingState
from .regex_rules import (
    DEFAULT_CHAPTER_REGEX,
    list_rule_files,
    load_rule_pattern,
)
from .app_paths import get_app_dir, get_data_dir
from .presets import PresetStore, clamp_to_screen, PRESET_STYLE_KEYS
from .progress import ProgressStore


class QtReaderView:
    def __init__(self, parent: Optional[QWidget] = None):
        self.widget = QTextBrowser(parent)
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


class ChapterListDialog(QDialog):
    """Dialog to display and select chapters."""

    def __init__(self, chapters: list[str], current_index: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Chapter List")
        self.resize(400, 500)

        layout = QVBoxLayout(self)

        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget)

        for chapter in chapters:
            self.list_widget.addItem(chapter)

        if 0 <= current_index < len(chapters):
            self.list_widget.setCurrentRow(current_index)
            item = self.list_widget.item(current_index)
            if item:
                self.list_widget.scrollToItem(
                    item, QListWidget.ScrollHint.PositionAtCenter
                )

        self.list_widget.itemDoubleClicked.connect(self.accept)

        self._shortcut_enter = QShortcut(QKeySequence(Qt.Key_Return), self)
        self._shortcut_enter.activated.connect(self.accept)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_selected_index(self) -> int:
        return self.list_widget.currentRow()


class RuleListDialog(QDialog):
    """Dialog to select a chapter parsing rule."""

    def __init__(self, rules: list[str], current_index: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Chapter Rules")
        self.resize(360, 420)

        layout = QVBoxLayout(self)

        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget)

        for rule in rules:
            self.list_widget.addItem(rule)

        if 0 <= current_index < len(rules):
            self.list_widget.setCurrentRow(current_index)
            item = self.list_widget.item(current_index)
            if item:
                self.list_widget.scrollToItem(
                    item, QListWidget.ScrollHint.PositionAtCenter
                )

        self.list_widget.itemDoubleClicked.connect(self.accept)

        self._shortcut_enter = QShortcut(QKeySequence(Qt.Key_Return), self)
        self._shortcut_enter.activated.connect(self.accept)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_selected_index(self) -> int:
        return self.list_widget.currentRow()


class SettingsDialog(QDialog):
    """Settings dialog with font, size, colors, and hotkey controls."""

    def __init__(self, settings_controller, preset_store, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(400)
        self.settings_controller = settings_controller
        self.preset_store = preset_store
        self._current_settings = settings_controller.get_settings().copy()
        self._main_window = parent  # Store reference to MainWindow

        # Snapshot settings and window geometry on open (for Cancel rollback)
        self._snapshot: Dict[str, Any] = dict(self._current_settings)
        parent_geo = parent.geometry() if parent is not None else QRect()
        self._snapshot_geometry: Tuple[int, int, int, int] = (
            parent_geo.x(),
            parent_geo.y(),
            parent_geo.width(),
            parent_geo.height(),
        )

        layout = QVBoxLayout(self)

        # Form layout for settings
        form = QFormLayout()

        # Font family
        self.font_combo = QComboBox()
        self.font_combo.addItems(
            ["Noto Sans", "Microsoft YaHei", "SimSun", "Arial", "Times New Roman"]
        )
        self.font_combo.setCurrentText(
            self._current_settings.get("font_family", "Noto Sans")
        )
        self.font_combo.currentTextChanged.connect(self._on_font_changed)
        form.addRow("Font:", self.font_combo)

        # Font size
        self.size_spin = QSpinBox()
        self.size_spin.setRange(8, 72)
        self.size_spin.setValue(self._current_settings.get("font_size", 18))
        self.size_spin.valueChanged.connect(self._on_size_changed)
        form.addRow("Size:", self.size_spin)

        # Line height
        self.line_height_spin = QDoubleSpinBox()
        self.line_height_spin.setRange(1.0, 3.0)
        self.line_height_spin.setDecimals(2)
        self.line_height_spin.setSingleStep(0.05)
        self.line_height_spin.setValue(
            float(self._current_settings.get("line_height", 1.3))
        )
        self.line_height_spin.valueChanged.connect(self._on_line_height_changed)
        form.addRow("Line Height:", self.line_height_spin)

        # Text color
        self.text_color_btn = QPushButton()
        self._text_color = self._current_settings.get("text_color", "#111111")
        self._update_color_button(self.text_color_btn, self._text_color)
        self.text_color_btn.clicked.connect(self._pick_text_color)
        form.addRow("Text Color:", self.text_color_btn)

        # Background color (window frame background, live preview)
        self.bg_color_btn = QPushButton()
        self._bg_color = self._current_settings.get("bg_color", "#FFFFFF")
        self._update_color_button(self.bg_color_btn, self._bg_color)
        self.bg_color_btn.clicked.connect(self._pick_bg_color)
        form.addRow("Background Color:", self.bg_color_btn)

        # Window opacity control (0.1-100)
        opacity_layout = QHBoxLayout()
        self.opacity_spin = QDoubleSpinBox()
        self.opacity_spin.setRange(0.1, 100.0)
        self.opacity_spin.setSingleStep(0.1)
        self.opacity_spin.setDecimals(1)
        self.opacity_spin.setValue(self._current_settings.get("window_opacity", 100))
        self.opacity_spin.valueChanged.connect(self._on_opacity_changed)
        opacity_layout.addWidget(self.opacity_spin)
        self.opacity_label = QLabel(f"{self.opacity_spin.value():.1f}%")
        self.opacity_label.setMinimumWidth(50)
        opacity_layout.addWidget(self.opacity_label)
        form.addRow("Window Opacity:", opacity_layout)

        # Auto-hide on mouse leave checkbox
        self.auto_hide_checkbox = QCheckBox("Hide window when mouse leaves")
        self.auto_hide_checkbox.setChecked(
            self._current_settings.get("auto_hide_enabled", False)
        )
        self.auto_hide_checkbox.stateChanged.connect(self._on_auto_hide_changed)
        form.addRow("Auto-hide:", self.auto_hide_checkbox)

        # Presets area (group inside the 常规 tab)
        presets_group = QGroupBox("预设")
        presets_layout = QVBoxLayout(presets_group)

        self.preset_combo = QComboBox()
        self.preset_combo.addItems(self.preset_store.list_presets())
        presets_layout.addWidget(self.preset_combo)

        preset_buttons_layout = QHBoxLayout()
        self.preset_apply_btn = QPushButton("应用")
        self.preset_save_btn = QPushButton("另存为…")
        self.preset_delete_btn = QPushButton("删除")
        preset_buttons_layout.addWidget(self.preset_apply_btn)
        preset_buttons_layout.addWidget(self.preset_save_btn)
        preset_buttons_layout.addWidget(self.preset_delete_btn)
        presets_layout.addLayout(preset_buttons_layout)

        self.preset_apply_btn.clicked.connect(self._apply_preset)
        self.preset_save_btn.clicked.connect(self._save_preset_as)
        self.preset_delete_btn.clicked.connect(self._delete_preset)

        general_page = QWidget()
        general_layout = QVBoxLayout(general_page)
        general_layout.addLayout(form)
        general_layout.addWidget(presets_group)

        # Preview area
        preview_label = QLabel("Preview:")
        general_layout.addWidget(preview_label)
        self.preview = QTextBrowser()
        self.preview.setMaximumHeight(100)
        self._update_preview()
        general_layout.addWidget(self.preview)

        # Tabs: 常规设置 + 快捷键说明
        self.tabs = QTabWidget()
        self.tabs.addTab(general_page, "常规")
        self.tabs.addTab(self._build_shortcuts_help_page(), "快捷键")
        layout.addWidget(self.tabs)

        # Buttons
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _update_color_button(self, btn, color):
        btn.setStyleSheet(f"background-color: {color}; min-width: 60px;")
        btn.setText(color)

    def _update_preview(self):
        from .style import wrap_html_with_style

        html = wrap_html_with_style(
            "<p>Sample text 示例文字</p>", self._current_settings
        )
        self.preview.setHtml(html)

    def _build_shortcuts_help_page(self) -> QTextBrowser:
        """Build the shortcuts help page shown in the settings dialog."""
        help_browser = QTextBrowser()
        help_browser.setOpenExternalLinks(False)
        help_browser.setHtml(
            "<html><head><style>"
            "body { font-family: 'Noto Sans'; font-size: 13px; }"
            "td { padding: 3px 10px; }"
            "td.key { font-weight: bold; white-space: nowrap; }"
            "</style></head><body>"
            "<table>"
            "<tr><td class='key'>Ctrl+O</td><td>打开文件</td></tr>"
            "<tr><td class='key'>Ctrl+P</td><td>打开设置</td></tr>"
            "<tr><td class='key'>Ctrl+I</td><td>章节列表</td></tr>"
            "<tr><td class='key'>Ctrl+U</td><td>切换章节拆分规则</td></tr>"
            "<tr><td class='key'>← / →</td><td>上一章 / 下一章</td></tr>"
            "<tr><td class='key'>Ctrl+F</td><td>搜索（范围：当前章节 / 全书；输入即搜）</td></tr>"
            "<tr><td class='key'>回车</td><td>搜索：下一条（Shift+回车 / F3 / Shift+F3 同义）</td></tr>"
            "<tr><td class='key'>Esc</td><td>搜索：关闭并清除高亮</td></tr>"
            "<tr><td class='key'>Ctrl+T</td><td>添加书签</td></tr>"
            "<tr><td class='key'>Ctrl+Shift+T</td><td>书签列表（双击跳转，跨书自动切书）</td></tr>"
            "<tr><td class='key'>Ctrl+B</td><td>显示 / 隐藏窗口（全局热键，固定不可自定义）</td></tr>"
            "</table>"
            "<p>自动隐藏：开启后鼠标离开窗口即隐藏（常规页可设置）。</p>"
            "</body></html>"
        )
        return help_browser

    def _on_font_changed(self, font):
        self._current_settings["font_family"] = font
        self.settings_controller.update_setting("font_family", font, persist=False)
        self._update_preview()

    def _on_size_changed(self, size):
        self._current_settings["font_size"] = size
        self.settings_controller.update_setting("font_size", size, persist=False)
        self._update_preview()

    def _pick_text_color(self):
        color = QColorDialog.getColor(QColor(self._text_color), self)
        if color.isValid():
            self._text_color = color.name()
            self._current_settings["text_color"] = self._text_color
            self._update_color_button(self.text_color_btn, self._text_color)
            self.settings_controller.update_setting(
                "text_color", self._text_color, persist=False
            )
            self._update_preview()

    def _on_line_height_changed(self, value):
        self._current_settings["line_height"] = value
        self.settings_controller.update_setting("line_height", value, persist=False)
        self._update_preview()

    def _pick_bg_color(self):
        color = QColorDialog.getColor(QColor(self._bg_color), self)
        if color.isValid():
            self._bg_color = color.name()
            self._current_settings["bg_color"] = self._bg_color
            self._update_color_button(self.bg_color_btn, self._bg_color)
            self.settings_controller.update_setting(
                "bg_color", self._bg_color, persist=False
            )
            if self._main_window and hasattr(self._main_window, "set_bg_color"):
                self._main_window.set_bg_color(self._bg_color)

    # ---- Presets ----

    def _refresh_preset_combo(self, select_name: Optional[str] = None) -> None:
        self.preset_combo.clear()
        self.preset_combo.addItems(self.preset_store.list_presets())
        if select_name is not None:
            index = self.preset_combo.findText(select_name)
            if index >= 0:
                self.preset_combo.setCurrentIndex(index)

    def _sync_widgets_from_settings(self) -> None:
        """Reflect the (possibly preset-merged) settings in the dialog controls."""
        self.font_combo.setCurrentText(
            self._current_settings.get("font_family", "Noto Sans")
        )
        self.size_spin.setValue(int(self._current_settings.get("font_size", 18)))
        self.line_height_spin.setValue(
            float(self._current_settings.get("line_height", 1.3))
        )
        self._text_color = self._current_settings.get("text_color", "#111111")
        self._update_color_button(self.text_color_btn, self._text_color)
        self._bg_color = self._current_settings.get("bg_color", "#FFFFFF")
        self._update_color_button(self.bg_color_btn, self._bg_color)
        self.opacity_spin.setValue(
            float(self._current_settings.get("window_opacity", 100))
        )

    def _screen_tuple(self) -> Tuple[int, int, int, int]:
        screen = self.screen()
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        return (geo.x(), geo.y(), geo.width(), geo.height())

    def _apply_preset(self) -> None:
        name = self.preset_combo.currentText()
        if not name:
            return
        preset = self.preset_store.get_preset(name)
        if not preset:
            return
        # Merge semantics: style keys missing from the preset keep current values
        for key in PRESET_STYLE_KEYS:
            if key in preset:
                self._current_settings[key] = preset[key]
                self.settings_controller.update_setting(
                    key, preset[key], persist=False
                )
        self._sync_widgets_from_settings()
        self._update_preview()
        if self._main_window:
            if hasattr(self._main_window, "set_bg_color"):
                self._main_window.set_bg_color(
                    self._current_settings.get("bg_color", "#FFFFFF")
                )
            if hasattr(self._main_window, "apply_geometry"):
                position = preset.get("position", [100, 100])
                size = preset.get("size", [400, 500])
                x, y, w, h = clamp_to_screen(
                    int(position[0]),
                    int(position[1]),
                    int(size[0]),
                    int(size[1]),
                    self._screen_tuple(),
                )
                self._main_window.apply_geometry(x, y, w, h)

    def _save_preset_as(self) -> None:
        count = len(self.preset_store.list_presets())
        name, ok = QInputDialog.getText(
            self, "另存为预设", "预设名称:", text=f"预设 {count + 1}"
        )
        if not ok or not name.strip():
            return
        name = name.strip()
        geo = (
            self._main_window.geometry()
            if self._main_window is not None
            else self.geometry()
        )
        data: Dict[str, Any] = {
            key: self._current_settings.get(key) for key in PRESET_STYLE_KEYS
        }
        data["position"] = [geo.x(), geo.y()]
        data["size"] = [geo.width(), geo.height()]
        self.preset_store.save_preset(name, data)
        self._refresh_preset_combo(select_name=name)

    def _delete_preset(self) -> None:
        name = self.preset_combo.currentText()
        if not name:
            return
        if self.preset_store.delete_preset(name):
            self._refresh_preset_combo()

    def _on_opacity_changed(self, value):
        self._current_settings["window_opacity"] = value
        self.opacity_label.setText(f"{value:.1f}%")
        # Apply immediately for live preview
        if self._main_window and hasattr(self._main_window, "set_window_opacity"):
            self._main_window.set_window_opacity(value)

    def _on_auto_hide_changed(self, state):
        self._current_settings["auto_hide_enabled"] = state == Qt.Checked.value

    def accept(self):
        # Persist all settings on OK
        for key, value in self._current_settings.items():
            self.settings_controller.update_setting(key, value, persist=True)
        super().accept()

    def reject(self):
        # Restore the open-time snapshot. Style keys are written back with
        # persist=True so memory AND disk revert — this fixes the pre-existing
        # bug where cancelled edits were persisted by the next dialog OK.
        for key in PRESET_STYLE_KEYS:
            if key in self._snapshot:
                self.settings_controller.update_setting(
                    key, self._snapshot[key], persist=True
                )
        if self._main_window and hasattr(self._main_window, "set_window_opacity"):
            self._main_window.set_window_opacity(
                self._snapshot.get("window_opacity", 100)
            )
        if self._main_window and hasattr(self._main_window, "set_bg_color"):
            self._main_window.set_bg_color(self._snapshot.get("bg_color", "#FFFFFF"))
        if self._main_window and hasattr(self._main_window, "apply_geometry"):
            x, y, w, h = self._snapshot_geometry
            self._main_window.apply_geometry(x, y, w, h)
        self.settings_controller.apply_settings_to_view()
        super().reject()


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
        self.setFixedHeight(30)
        self._drag_pos: Optional[QPoint] = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 5, 0)
        layout.setSpacing(5)

        self.title_label = QLabel("Reader")
        self.title_label.setStyleSheet("font-weight: bold; color: #333;")
        layout.addWidget(self.title_label)
        layout.addStretch()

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

        self._prev_btn = QPushButton("上一个")
        layout.addWidget(self._prev_btn)

        self._next_btn = QPushButton("下一个")
        layout.addWidget(self._next_btn)

        # Same frameless style as the TitleBar close button
        self._close_btn = QPushButton("关闭")
        self._close_btn.setStyleSheet(
            "QPushButton { border: none; background: transparent; } "
            "QPushButton:hover { background: #e81123; color: white; }"
        )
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


class AddBookmarkDialog(QDialog):
    """Dialog asking for a bookmark name (prefilled with the chapter title)."""

    def __init__(self, default_name: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("添加书签")
        self.setMinimumWidth(300)

        layout = QVBoxLayout(self)

        self.name_edit = QLineEdit(default_name)
        self.name_edit.selectAll()
        layout.addWidget(self.name_edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_name(self) -> str:
        """Return the trimmed bookmark name entered by the user."""
        return self.name_edit.text().strip()


class BookmarkListDialog(QDialog):
    """Dialog listing bookmarks across books, with delete and jump.

    Entries are (resolved_path_str, bookmark_dict) pairs as returned by
    ProgressStore.list_all_bookmarks(). Rows whose book file no longer
    exists are disabled (greyed out, tooltip "文件不存在"). Deletions are
    recorded in `removed` as (path_str, bookmark_id) pairs for the caller
    to persist via ProgressStore.remove_bookmark().
    """

    def __init__(self, bookmarks: List[Tuple[str, Dict[str, Any]]], parent=None):
        super().__init__(parent)
        self.setWindowTitle("书签")
        self.resize(460, 420)
        self._entries: List[Tuple[str, Dict[str, Any]]] = list(bookmarks)
        self.removed: List[Tuple[str, str]] = []

        layout = QVBoxLayout(self)

        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget)

        for book_path, bookmark in self._entries:
            self.list_widget.addItem(self._make_item(book_path, bookmark))

        self.list_widget.itemDoubleClicked.connect(self.accept)

        self._shortcut_enter = QShortcut(QKeySequence(Qt.Key_Return), self)
        self._shortcut_enter.activated.connect(self.accept)

        self.delete_btn = QPushButton("删除")
        self.delete_btn.clicked.connect(self._delete_selected)
        layout.addWidget(self.delete_btn)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @staticmethod
    def _make_item(book_path: str, bookmark: Dict[str, Any]) -> QListWidgetItem:
        """Build one list row; disable it when the book file is gone."""
        name = str(bookmark.get("name", ""))
        chapter_title = str(bookmark.get("chapter_title", ""))
        ratio = float(bookmark.get("scroll_ratio", 0.0))
        item = QListWidgetItem(
            f"{name} — {Path(book_path).stem} · {chapter_title} · {round(ratio * 100)}%"
        )
        if not Path(book_path).exists():
            item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            item.setToolTip("文件不存在")
        return item

    def _delete_selected(self) -> None:
        """Remove the selected (enabled) entry; the caller persists the change."""
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self._entries):
            return
        item = self.list_widget.item(row)
        if item is None or not (item.flags() & Qt.ItemIsEnabled):
            return
        book_path, bookmark = self._entries[row]
        self.list_widget.takeItem(row)
        self._entries.pop(row)
        self.removed.append((book_path, str(bookmark.get("id", ""))))

    def get_selected(self) -> Optional[Tuple[str, Dict[str, Any]]]:
        """Return the selected (enabled) entry, or None when nothing is usable."""
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self._entries):
            return None
        item = self.list_widget.item(row)
        if item is None or not (item.flags() & Qt.ItemIsEnabled):
            return None
        return self._entries[row]


class MainWindow(QMainWindow):
    def __init__(self, settings_path: Optional[Path] = None):
        super().__init__()
        self.setWindowTitle("Reader")
        self.resize(900, 600)
        self.setMinimumSize(200, 100)
        self.setMouseTracking(True)

        # Frameless window with transparent background
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)

        app_dir = get_app_dir()
        if settings_path is None:
            settings_path = app_dir / "settings.json"

        self.settings_store = SettingsStore(settings_path)
        self.reading_state = ReadingState(app_dir / "reading_state.json")
        self.reader_core = ReaderCore()
        self.settings_controller = SettingsController(self.settings_store)
        self.preset_store = PresetStore()
        self.progress_store = ProgressStore()
        self._current_file: Optional[Path] = None  # Track currently opened file

        # Reset auto-hide on each startup (opacity is restored from saved value)
        self.settings_store.save({"auto_hide_enabled": False}, debounce_ms=0)

        # Transparent frame as central widget
        self._frame = TransparentFrame()
        self._frame.setMouseTracking(True)
        self.setCentralWidget(self._frame)

        # Apply persisted background color to the window frame
        self._frame.set_bg_color(
            QColor(self.settings_store.get().get("bg_color", "#FFFFFF"))
        )

        # Main layout
        main_layout = QVBoxLayout(self._frame)
        main_layout.setContentsMargins(1, 1, 1, 1)  # Thin border
        main_layout.setSpacing(0)

        # Custom title bar
        self._title_bar = TitleBar()
        main_layout.addWidget(self._title_bar)
        # Title-bar 📌 button opens the bookmark list dialog
        self._title_bar.bookmark_btn.clicked.connect(self._open_bookmark_list)

        # Reader view (main content area)
        self.reader_view = QtReaderView()
        self.reader_view.widget.setMouseTracking(True)
        # Hide scrollbars but keep scrolling enabled
        self.reader_view.widget.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.reader_view.widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # Make text browser background transparent, ensure viewport is also transparent
        self.reader_view.widget.setStyleSheet(
            "QTextBrowser { background: transparent; border: none; }"
            "QTextBrowser > QWidget { background: transparent; }"
        )
        # Ensure the viewport is transparent
        viewport = self.reader_view.widget.viewport()
        if viewport:
            viewport.setAutoFillBackground(False)
        main_layout.addWidget(self.reader_view.widget, stretch=1)

        # Prevent content-dependent minimum width from QTextBrowser
        self.reader_view.widget.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        self.reader_view.widget.setMinimumWidth(0)

        # Connect text browser to frame for wheel event forwarding
        self._frame.set_text_browser(self.reader_view.widget)

        # In-book search bar (docked below the reader view, hidden by default)
        self.search_bar = SearchBar()
        main_layout.addWidget(self.search_bar)
        self.search_bar.hide()
        self._matches: List[TextMatch] = []
        self._match_pos: int = 0
        self._search_query: str = ""  # Query the current _matches were found with
        self._search_bar_active = False  # Pauses auto-hide while the bar is open

        # Search shortcuts: Ctrl+F opens, F3/Shift+F3 navigate matches
        self._shortcut_search = QShortcut(QKeySequence("Ctrl+F"), self)
        self._shortcut_search.activated.connect(self._open_search)

        self._shortcut_search_next = QShortcut(QKeySequence("F3"), self)
        self._shortcut_search_next.activated.connect(lambda: self._go_match(1))

        self._shortcut_search_prev = QShortcut(QKeySequence("Shift+F3"), self)
        self._shortcut_search_prev.activated.connect(lambda: self._go_match(-1))

        # Bar-local shortcuts: Shift+Return = previous match, Esc = close
        self._search_prev_shortcut = QShortcut(
            QKeySequence("Shift+Return"), self.search_bar
        )
        self._search_prev_shortcut.activated.connect(lambda: self._go_match(-1))
        self._search_close_esc = QShortcut(QKeySequence(Qt.Key_Escape), self.search_bar)
        self._search_close_esc.activated.connect(self._close_search)

        # Search triggers: 输入即搜（textChanged 防抖，绕开 IME 回车时序），
        # Return 在文本变化时立即搜索、否则前进到下一条，scope combo 总是
        # 立即重搜，按钮导航，关闭隐藏搜索条。
        self._search_debounce = QTimer(self)
        self._search_debounce.setSingleShot(True)
        self._search_debounce.setInterval(150)
        self._search_debounce.timeout.connect(self._on_search_debounce)
        self.search_bar._query_edit.textChanged.connect(self._on_search_text_changed)
        self.search_bar._query_edit.returnPressed.connect(self._on_search_return)
        self.search_bar._scope_combo.currentIndexChanged.connect(self._run_search)
        self.search_bar._prev_btn.clicked.connect(lambda: self._go_match(-1))
        self.search_bar._next_btn.clicked.connect(lambda: self._go_match(1))
        self.search_bar._close_btn.clicked.connect(self._close_search)

        # Connect scroll signal to update title bar percentage
        self.reader_view.widget.verticalScrollBar().valueChanged.connect(
            self._update_title_bar
        )

        # Keyboard shortcuts (Ctrl+O for Import, Ctrl+P for Settings)
        self._shortcut_import = QShortcut(QKeySequence("Ctrl+O"), self)
        self._shortcut_import.activated.connect(self.import_file_dialog)

        self._shortcut_settings = QShortcut(QKeySequence("Ctrl+P"), self)
        self._shortcut_settings.activated.connect(self.open_settings)

        # Chapter navigation shortcuts (Left/Right arrows)
        self._shortcut_prev = QShortcut(QKeySequence(Qt.Key_Left), self)
        self._shortcut_prev.activated.connect(self.go_prev_chapter)

        self._shortcut_next = QShortcut(QKeySequence(Qt.Key_Right), self)
        self._shortcut_next.activated.connect(self.go_next_chapter)

        # Chapter list shortcut (Ctrl+I)
        self._shortcut_toc = QShortcut(QKeySequence("Ctrl+I"), self)
        self._shortcut_toc.activated.connect(self.open_chapter_list)

        # Chapter rule selector shortcut (Ctrl+U)
        self._shortcut_rules = QShortcut(QKeySequence("Ctrl+U"), self)
        self._shortcut_rules.activated.connect(self.open_rule_selector)

        # Bookmarks: T adds one at the current position, Ctrl+Shift+B lists all
        self._shortcut_add_bookmark = QShortcut(QKeySequence("Ctrl+T"), self)
        self._shortcut_add_bookmark.activated.connect(self._add_bookmark)

        self._shortcut_bookmark_list = QShortcut(QKeySequence("Ctrl+Shift+T"), self)
        self._shortcut_bookmark_list.activated.connect(self._open_bookmark_list)

        # Apply window opacity (restore saved value)
        _saved_opacity = self.settings_store.get().get("window_opacity", 100)
        self.set_window_opacity(_saved_opacity)

        # Tray
        self.tray = QSystemTrayIcon(self)
        self.tray.setIcon(QIcon())
        menu = QMenu(self)
        exit_act = QAction("Exit", self)
        exit_act.triggered.connect(self.close)
        menu.addAction(exit_act)
        self.tray.setContextMenu(menu)
        try:
            self.tray.show()
        except Exception:
            pass

        # Auto-hide using QTimer (thread-safe for Qt)
        self._auto_hide_timer = QTimer(self)
        self._auto_hide_timer.setSingleShot(True)
        self._auto_hide_timer.timeout.connect(self._do_hide)
        self._dialog_open = False  # Flag to prevent auto-hide when dialogs are open

        # Mouse tracking timer - checks if mouse is outside window bounds
        self._mouse_check_timer = QTimer(self)
        self._mouse_check_timer.setInterval(100)  # Check every 100ms
        self._mouse_check_timer.timeout.connect(self._check_mouse_position)
        self._mouse_check_timer.start()

        # Hotkey manager — 固定全局切屏热键（不可自定义）：Ctrl+B
        self.hotkey_manager = HotkeyManager()
        self.hotkey_manager.register_hotkey("Ctrl+B", self._toggle_visibility)

        # Link settings controller to view
        self.settings_controller.set_view(self.reader_view)
        self.settings_controller.apply_settings_to_view()

        # Auto-save reading state every 60 seconds
        self._auto_save_timer = QTimer(self)
        self._auto_save_timer.setInterval(60000)  # 60 seconds
        self._auto_save_timer.timeout.connect(self._save_reading_state)
        self._auto_save_timer.start()

        # Restore last reading state
        self._restore_reading_state()
        if not self._current_file:
            self._show_welcome_message()

    def set_window_opacity(self, opacity_percent: float) -> None:
        """Set window background opacity (0-100). Text remains opaque."""
        opacity_percent = max(0.0, min(100.0, opacity_percent))
        opacity = opacity_percent / 100.0
        self._frame.set_opacity(opacity)
        self._frame.repaint()
        self.repaint()

    def set_bg_color(self, color: str) -> None:
        """Set the window frame background color (CSS-style hex string)."""
        self._frame.set_bg_color(QColor(color))

    def apply_geometry(self, x: int, y: int, w: int, h: int) -> None:
        """Apply window geometry, clamped to the available screen area."""
        screen = self.screen()
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        available = screen.availableGeometry()
        cx, cy, cw, ch = clamp_to_screen(
            x,
            y,
            w,
            h,
            (available.x(), available.y(), available.width(), available.height()),
        )
        self.setGeometry(cx, cy, cw, ch)

    def _check_mouse_position(self) -> None:
        """Check if mouse is outside the entire window (including title bar)."""
        # Don't auto-hide if disabled, dialog/search bar is open, or window is hidden
        if self._dialog_open or self._search_bar_active or not self.isVisible():
            return
        if not self.settings_store.get().get("auto_hide_enabled", False):
            return

        # Get global mouse position and window geometry
        cursor_pos = QCursor.pos()  # Global mouse position
        window_rect = self.frameGeometry()  # Includes title bar

        # If mouse is outside window bounds, hide immediately
        if not window_rect.contains(cursor_pos):
            self.hide()

    def import_file_dialog(self) -> None:
        # Prevent auto-hide while dialog is open
        self._dialog_open = True
        self._auto_hide_timer.stop()
        fn, _ = QFileDialog.getOpenFileName(
            self, "Open text file", str(Path(".").resolve()), "Text Files (*.txt)"
        )
        self._dialog_open = False
        if fn:
            self.open_text_file(Path(fn))

    def open_text_file(
        self, path: Path, jump: Optional[Tuple[int, float]] = None
    ) -> None:
        # Switching books: persist the progress of the book we are leaving
        if self._current_file and self._current_file != path:
            self.progress_store.save_progress(
                self._current_file,
                self.reader_core.get_current_chapter_index(),
                self._current_scroll_ratio(),
            )
        # 文件可能在书签列表渲染与点击之间被删除：加载失败时保持 _current_file
        # 与当前视图不变，不让异常抛进 Qt 槽（容错方式同 _restore_reading_state）。
        try:
            self.reader_core.load_txt(
                path, chapter_pattern=self._get_chapter_pattern()
            )
        except Exception:
            QMessageBox.warning(self, "无法打开该书", f"无法打开文件：\n{path}")
            return
        self._current_file = path
        count = self.reader_core.get_chapter_count()

        # Chapter to show: an explicit jump (bookmark) wins, otherwise the
        # per-book saved progress applies. Both are clamped to valid chapters.
        progress = self.progress_store.get_progress(path)
        target_ratio: Optional[float] = None
        if jump is not None:
            chapter = max(0, min(jump[0], count - 1))
            target_ratio = float(jump[1])
        elif "chapter_index" in progress:
            chapter = max(0, min(int(progress["chapter_index"]), count - 1))
            target_ratio = float(progress.get("scroll_ratio", 0.0))
        else:
            chapter = 0
        self.reader_core.set_chapter_index(chapter)

        html = self.reader_core.get_current_chapter_html()
        self.reader_view.set_content(html)
        # Update title bar with chapter info
        self._update_title_bar()
        # ensure style applied
        self.settings_controller.apply_settings_to_view()
        # Keep an open search bar consistent with the new book's chapters
        self._refresh_search_after_chapter_change()
        # Scroll to the jumped/restored ratio once the content is rendered
        if target_ratio is not None:
            QTimer.singleShot(100, lambda: self._set_scroll_ratio(target_ratio))

    def _update_title_bar(self) -> None:
        """Update title bar with file name, chapter info, and scroll percentage."""
        if not self._current_file:
            self._title_bar.title_label.setText("Reader")
            return
        total = self.reader_core.get_chapter_count()
        current = (
            self.reader_core.get_current_chapter_index() + 1
        )  # 1-based for display

        # Calculate scroll percentage within current chapter
        scrollbar = self.reader_view.widget.verticalScrollBar()
        max_val = scrollbar.maximum()
        if max_val > 0:
            percentage = int(scrollbar.value() * 100 / max_val)
        else:
            percentage = 100  # Content fits without scrolling

        if total > 1:
            self._title_bar.title_label.setText(
                f"Reader - [{current}/{total}] {percentage}% | {self._current_file.name}"
            )
        else:
            self._title_bar.title_label.setText(
                f"Reader - {percentage}% | {self._current_file.name}"
            )

    def go_next_chapter(self) -> None:
        """Navigate to next chapter."""
        if self.reader_core.next_chapter():
            html = self.reader_core.get_current_chapter_html()
            self.reader_view.set_content(html)
            self.settings_controller.apply_settings_to_view()
            self._update_title_bar()
            # Scroll to top of new chapter
            self.reader_view.widget.verticalScrollBar().setValue(0)
            # Keep an open search bar consistent with the new chapter
            self._refresh_search_after_chapter_change()
            # Save reading state after chapter change
            self._save_reading_state()

    def go_prev_chapter(self) -> None:
        """Navigate to previous chapter."""
        if self.reader_core.prev_chapter():
            html = self.reader_core.get_current_chapter_html()
            self.reader_view.set_content(html)
            self.settings_controller.apply_settings_to_view()
            self._update_title_bar()
            # Scroll to top of new chapter
            self.reader_view.widget.verticalScrollBar().setValue(0)
            # Keep an open search bar consistent with the new chapter
            self._refresh_search_after_chapter_change()
            # Save reading state after chapter change
            self._save_reading_state()

    # ---- In-book search (Ctrl+F) ----

    def _open_search(self) -> None:
        """Show the search bar, focus the query edit and select all text."""
        self.search_bar.show()
        self._search_bar_active = True
        if self.search_bar.query():
            self._run_search()
        self.search_bar._query_edit.setFocus()
        self.search_bar._query_edit.selectAll()

    def _on_search_return(self) -> None:
        """Return in the query edit: re-search if text changed, then jump.

        Spec: 回车=搜索/下一条，Shift+回车=上一条。查询文本未变且已有命中时，
        Enter 前进到下一条（循环）；查询变化时重新搜索并锚定到当前可见位置
        的第一处命中，然后跳转到该锚定命中。
        """
        # IME 兼容：中文输入法用回车提交预编辑串时，returnPressed 可能在
        # 提交串写入 text() 之前触发，导致读到上一次的查询（结果滞后一次
        # 输入）。延迟到下一轮事件循环再读，保证输入法提交事件先被处理。
        QTimer.singleShot(0, self._process_search_return)

    def _process_search_return(self) -> None:
        if self.search_bar.query() != self._search_query:
            self._run_search()
            self._go_match(0)  # jump to the freshly anchored match
        elif self._matches:
            # 查询未变且已有命中：Enter 前进到下一条（循环）
            self._go_match(1)

    def _on_search_text_changed(self) -> None:
        """输入即搜：IME 提交串一落地（textChanged）就安排防抖重搜。

        修复"搜索滞后一次输入"：中文输入法按回车提交时 returnPressed 可能
        在提交串写入 text() 之前触发，按 Enter 驱动搜索必然有时序竞态；
        改为提交即搜后，无论 returnPressed 何时触发，结果都会在提交后
        150ms 内与输入对齐。
        """
        if not self._search_bar_active:
            return
        self._search_debounce.start()

    def _on_search_debounce(self) -> None:
        if not self._search_bar_active:
            return
        # Enter 路径已经搜过（_search_query 与输入一致）时不重复锚定
        if self.search_bar.query() != self._search_query:
            self._run_search()

    def _run_search(self) -> None:
        """Recompute matches for the current query/scope and update the counter."""
        query = self.search_bar.query()
        scope = self.search_bar.scope()
        self._search_query = query
        current = self.reader_core.get_current_chapter_index()
        self._matches = find_matches(
            self.reader_core.chapters, query, scope, current
        )
        # Re-anchor to the first match from the visible chapter onwards
        self._match_pos = 0
        for i, match in enumerate(self._matches):
            if match.chapter_index >= current:
                self._match_pos = i
                break
        if self._matches:
            self.search_bar.set_count(self._match_pos + 1, len(self._matches))
        else:
            # 0 命中：提示全书命中数，帮助发现"词在书里但不在当前章"。
            hint = ""
            if scope == SCOPE_CHAPTER and query:
                book_count = len(
                    find_matches(self.reader_core.chapters, query, SCOPE_BOOK, current)
                )
                if book_count:
                    hint = f"（全书{book_count}处）"
            self.search_bar.set_count(0, 0, hint)
        # 让屏幕与计数一致：当前章有命中就显示新查询的高亮预览，
        # 没有就清除旧高亮（否则屏幕上残留上一次查询的高亮）。
        self._render_search_preview()

    def _render_search_preview(self) -> None:
        """Re-render the current chapter so highlights match the current query.

        保持滚动位置（预览不跳转；跳转由 Enter/F3 的 scrollToAnchor 完成）。
        """
        current = self.reader_core.get_current_chapter_index()
        chapter_matches = [
            m for m in self._matches if m.chapter_index == current
        ]
        if chapter_matches:
            ranges = [
                (m.char_offset, m.char_offset + len(self._search_query))
                for m in chapter_matches
            ]
            scroll_pos = self.reader_view.widget.verticalScrollBar().value()
            chapter = self.reader_core.chapters[current]
            self.reader_view.set_content(
                render_chapter_html(chapter, ranges, -1)
            )
            self.settings_controller.apply_settings_to_view()
            self._update_title_bar()
            self.reader_view.widget.verticalScrollBar().setValue(scroll_pos)
        elif "hl_" in self.reader_view._inner_html:
            # 0 命中：清除上一轮查询残留的高亮渲染
            scroll_pos = self.reader_view.widget.verticalScrollBar().value()
            self.reader_view.set_content(
                self.reader_core.get_current_chapter_html()
            )
            self.settings_controller.apply_settings_to_view()
            self._update_title_bar()
            self.reader_view.widget.verticalScrollBar().setValue(scroll_pos)

    def _go_match(self, delta: int) -> None:
        """Jump to the next (delta=1) or previous (delta=-1) match."""
        if not self.search_bar.isVisible() or not self._matches:
            return
        total = len(self._matches)
        self._match_pos = (self._match_pos + delta) % total
        match = self._matches[self._match_pos]
        current = self.reader_core.get_current_chapter_index()
        if match.chapter_index != current and not self.reader_core.set_chapter_index(
            match.chapter_index
        ):
            return
        active = self._render_match_chapter()
        self.reader_view.widget.scrollToAnchor(f"hl_{active}")
        self.search_bar.set_count(self._match_pos + 1, total)
        self._save_reading_state()

    def _render_match_chapter(self) -> int:
        """Re-render the current match's chapter with its highlight ranges.

        Returns the index of the current match within that chapter's highlight
        list (the "hl_{active}" anchor suffix used for scrolling).
        """
        match = self._matches[self._match_pos]
        chapter_matches = [
            m for m in self._matches if m.chapter_index == match.chapter_index
        ]
        ranges = [
            (m.char_offset, m.char_offset + len(self._search_query))
            for m in chapter_matches
        ]
        active = chapter_matches.index(match)
        chapter = self.reader_core.chapters[match.chapter_index]
        self.reader_view.set_content(render_chapter_html(chapter, ranges, active))
        self.settings_controller.apply_settings_to_view()
        self._update_title_bar()
        return active

    def _close_search(self) -> None:
        """Hide the search bar and restore the plain (unhighlighted) view."""
        if not self.search_bar.isVisible():
            return
        # Record the pre-close scroll value before re-rendering resets it
        scroll_pos = self.reader_view.widget.verticalScrollBar().value()
        self.search_bar.hide()
        self._search_bar_active = False
        html = self.reader_core.get_current_chapter_html()
        self.reader_view.set_content(html)
        self.settings_controller.apply_settings_to_view()
        self._update_title_bar()
        self.reader_view.widget.verticalScrollBar().setValue(scroll_pos)
        self.reader_view.widget.setFocus()

    def _refresh_search_after_chapter_change(self) -> None:
        """Keep the open search bar consistent after a chapter/book change."""
        if not self._search_bar_active:
            return
        # _run_search 自带当前章高亮预览渲染，无需再单独渲染
        self._run_search()

    def _restore_reading_state(self) -> None:
        """Restore last opened file, chapter, scroll position, and window geometry on startup."""
        state = self.reading_state.get_state()

        # Restore window geometry
        geo = state.get("window_geometry")
        if geo and all(k in geo for k in ("x", "y", "width", "height")):
            self.setGeometry(geo["x"], geo["y"], geo["width"], geo["height"])

        # Restore last file
        last_file = self.reading_state.get_last_file()
        if last_file:
            try:
                # open_text_file 内部的 per-book 进度恢复与这里的 px 恢复并存，
                # reading_state px 恢复的 QSingleShot 后排程后到为准（见 commit 40a20ce）。
                self.open_text_file(last_file)

                # Restore chapter index
                chapter_idx = state.get("chapter_index", 0)
                if chapter_idx > 0 and self.reader_core.set_chapter_index(chapter_idx):
                    # Reload the correct chapter content
                    html = self.reader_core.get_current_chapter_html()
                    self.reader_view.set_content(html)
                    self.settings_controller.apply_settings_to_view()
                    self._update_title_bar()

                # Restore scroll position after content is loaded
                # Use QTimer to delay until content is rendered
                scroll_pos = state.get("scroll_position", 0)
                if scroll_pos > 0:
                    QTimer.singleShot(
                        100, lambda: self._set_scroll_position(scroll_pos)
                    )
            except Exception:
                pass  # File might be corrupted or inaccessible

    def _load_welcome_text(self) -> str:
        app_dir = get_data_dir()
        welcome_path = app_dir / "assets" / "welcome.txt"
        try:
            return welcome_path.read_text(encoding="utf-8")
        except Exception:
            return "Hello World"

    def _show_welcome_message(self) -> None:
        text = self._load_welcome_text()
        if not text.strip():
            text = "Hello World"
        html = f"<div>{text.replace('\n', '<br/>')}</div>"
        self.reader_view.set_content(html)
        self.settings_controller.apply_settings_to_view()
        self._update_title_bar()

    def _get_regex_dir(self) -> Path:
        app_dir = get_data_dir()
        return app_dir / "assets" / "regex"

    def _get_chapter_pattern(self) -> str:
        settings = self.settings_store.get()
        rule_file = settings.get("chapter_rule_file")
        regex_dir = self._get_regex_dir()
        pattern, _error = load_rule_pattern(regex_dir, rule_file)
        return pattern

    def open_rule_selector(self) -> None:
        regex_dir = self._get_regex_dir()
        rules = list_rule_files(regex_dir)
        if not rules:
            QMessageBox.information(
                self,
                "Chapter Rules",
                "No rule files found in assets/regex.",
            )
            return

        rule_names = [p.name for p in rules]
        current_rule = self.settings_store.get().get("chapter_rule_file")
        try:
            current_index = rule_names.index(current_rule)
        except ValueError:
            current_index = 0

        self._dialog_open = True
        self._auto_hide_timer.stop()

        dlg = RuleListDialog(rule_names, current_index, self)
        if dlg.exec():
            idx = dlg.get_selected_index()
            if 0 <= idx < len(rule_names):
                selected = rule_names[idx]
                self.settings_controller.update_setting(
                    "chapter_rule_file", selected, persist=True
                )
                regex_dir = self._get_regex_dir()
                pattern, error = load_rule_pattern(regex_dir, selected)
                if error is not None:
                    self.settings_controller.update_setting(
                        "chapter_rule_file", "默认.txt", persist=True
                    )
                    QMessageBox.warning(
                        self,
                        "Chapter Rules",
                        "Selected rule is invalid or empty. Falling back to default rule.",
                    )
                    pattern = DEFAULT_CHAPTER_REGEX
                    if selected != "默认.txt":
                        selected = "默认.txt"
                if self._current_file:
                    self.reader_core.load_txt(self._current_file, chapter_pattern=pattern)
                    html = self.reader_core.get_current_chapter_html()
                    self.reader_view.set_content(html)
                    self.settings_controller.apply_settings_to_view()
                    self._update_title_bar()
                    self.reader_view.widget.verticalScrollBar().setValue(0)
                    self.reading_state.reset_position(self._current_file)
                    # Rule change re-chaptered the book: zero its progress
                    # (bookmarks are kept; jumps stay safe via clamping).
                    self.progress_store.save_progress(self._current_file, 0, 0.0)
                    self._refresh_search_after_chapter_change()

        self._dialog_open = False

    def _set_scroll_position(self, pos: int) -> None:
        """Set scroll position (called after content is rendered)."""
        scrollbar = self.reader_view.widget.verticalScrollBar()
        scrollbar.setValue(pos)

    def _set_scroll_ratio(self, ratio: float) -> None:
        """Scroll to a 0..1 ratio of the chapter (called after content is rendered)."""
        scrollbar = self.reader_view.widget.verticalScrollBar()
        scrollbar.setValue(round(ratio * scrollbar.maximum()))

    def _current_scroll_ratio(self) -> float:
        """Current scroll position as a 0..1 ratio (0.0 when there is nothing to scroll)."""
        scrollbar = self.reader_view.widget.verticalScrollBar()
        maximum = scrollbar.maximum()
        if maximum == 0:
            return 0.0
        return scrollbar.value() / maximum

    def _save_reading_state(self) -> None:
        """Save current reading state."""
        scroll_pos = self.reader_view.widget.verticalScrollBar().value()
        chapter_idx = self.reader_core.current_index if self.reader_core.chapters else 0
        geo = self.geometry()
        self.reading_state.save_state(
            file_path=self._current_file,
            chapter_index=chapter_idx,
            scroll_position=scroll_pos,
            window_geometry={
                "x": geo.x(),
                "y": geo.y(),
                "width": geo.width(),
                "height": geo.height(),
            },
        )
        # Per-book progress persistence (skipped when no book is open)
        if self._current_file:
            self.progress_store.save_progress(
                self._current_file, chapter_idx, self._current_scroll_ratio()
            )

    def closeEvent(self, event):
        """Save reading state when window is closed."""
        self._save_reading_state()
        super().closeEvent(event)

    def open_settings(self) -> None:
        # Prevent auto-hide while dialog is open
        self._dialog_open = True
        self._auto_hide_timer.stop()
        dlg = SettingsDialog(self.settings_controller, self.preset_store, self)
        if dlg.exec():
            # Dialog accepted - apply opacity from dialog's settings
            opacity = dlg._current_settings.get("window_opacity", 100)
            self.set_window_opacity(opacity)
        self._dialog_open = False

    def open_chapter_list(self) -> None:
        """Open chapter list dialog."""
        chapters = self.reader_core.chapters
        if not chapters:
            return

        chapter_titles = [c.title for c in chapters]
        current_index = self.reader_core.current_index

        self._dialog_open = True
        self._auto_hide_timer.stop()

        dlg = ChapterListDialog(chapter_titles, current_index, self)
        if dlg.exec():
            idx = dlg.get_selected_index()
            if 0 <= idx < len(chapters) and idx != current_index:
                if self.reader_core.set_chapter_index(idx):
                    html = self.reader_core.get_current_chapter_html()
                    self.reader_view.set_content(html)
                    self.settings_controller.apply_settings_to_view()
                    self._update_title_bar()
                    self.reader_view.widget.verticalScrollBar().setValue(0)
                    self._save_reading_state()
                    self._refresh_search_after_chapter_change()

        self._dialog_open = False

    # ---- Bookmarks (Ctrl+T add / Ctrl+Shift+T list / TitleBar 📌) ----

    def _add_bookmark(self) -> None:
        """Add a bookmark at the current position after asking for a name."""
        if not self._current_file or not self.reader_core.chapters:
            QMessageBox.information(self, "添加书签", "请先打开一本书。")
            return
        chapter_idx = self.reader_core.get_current_chapter_index()
        chapter_title = self.reader_core.chapters[chapter_idx].title

        self._dialog_open = True
        self._auto_hide_timer.stop()

        dlg = AddBookmarkDialog(chapter_title, self)
        if dlg.exec():
            name = dlg.get_name()
            if name:
                self.progress_store.add_bookmark(
                    self._current_file,
                    name,
                    chapter_idx,
                    chapter_title,
                    self._current_scroll_ratio(),
                )

        self._dialog_open = False

    def _open_bookmark_list(self) -> None:
        """Show all bookmarks; jump to the selected one (across books)."""
        self._dialog_open = True
        self._auto_hide_timer.stop()

        dlg = BookmarkListDialog(self.progress_store.list_all_bookmarks(), self)
        accepted = dlg.exec()

        self._dialog_open = False

        # Deletions take effect immediately, even when the dialog is cancelled
        for book_path, bookmark_id in dlg.removed:
            self.progress_store.remove_bookmark(Path(book_path), bookmark_id)

        if accepted:
            selected = dlg.get_selected()
            if selected:
                book_path, bookmark = selected
                self.jump_to_bookmark(
                    Path(book_path),
                    int(bookmark.get("chapter_index", 0)),
                    float(bookmark.get("scroll_ratio", 0.0)),
                )

    def jump_to_bookmark(
        self, book_path: Path, chapter_index: int, scroll_ratio: float
    ) -> None:
        """Jump to a bookmark, switching books first when necessary."""
        if not self._current_file or self._current_file != Path(book_path):
            self.open_text_file(Path(book_path), jump=(chapter_index, scroll_ratio))
            # Cross-book jump also persists state, mirroring the same-book path
            self._save_reading_state()
            return
        # Same book: jump within the current chapter list (clamped)
        count = self.reader_core.get_chapter_count()
        chapter = max(0, min(chapter_index, count - 1))
        if self.reader_core.set_chapter_index(chapter):
            html = self.reader_core.get_current_chapter_html()
            self.reader_view.set_content(html)
            self.settings_controller.apply_settings_to_view()
            self._update_title_bar()
            self._refresh_search_after_chapter_change()
            QTimer.singleShot(100, lambda: self._set_scroll_ratio(scroll_ratio))
            self._save_reading_state()

    def _do_hide(self) -> None:
        try:
            self.hide()
        except Exception:
            pass

    def _toggle_visibility(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.show()


def run_app():
    app = QApplication.instance() or QApplication([])
    mw = MainWindow()
    mw.show()
    return app.exec()
