"""Dialogs: chapter list, rule selector, settings, bookmarks."""

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..app_version import APP_VERSION
from ..models import (
    DEFAULT_WHEEL_SCROLL_LINES,
    WHEEL_SCROLL_LINES_MAX,
    WHEEL_SCROLL_LINES_MIN,
)
from ..presets import PRESET_STYLE_KEYS, clamp_to_screen
from ..updater import RELEASES_PAGE_URL


def _localize_buttons(box: QDialogButtonBox) -> None:
    """Force Chinese captions on standard buttons (locale-independent)."""
    for role, text in (
        (QDialogButtonBox.StandardButton.Ok, "确定"),
        (QDialogButtonBox.StandardButton.Cancel, "取消"),
        (QDialogButtonBox.StandardButton.Yes, "是"),
        (QDialogButtonBox.StandardButton.No, "否"),
    ):
        button = box.button(role)
        if button is not None:
            button.setText(text)



class ChapterListDialog(QDialog):
    """Dialog to display and select chapters."""

    def __init__(self, chapters: list[str], current_index: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("章节列表")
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
        _localize_buttons(buttons)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_selected_index(self) -> int:
        return self.list_widget.currentRow()

class RuleListDialog(QDialog):
    """Dialog to select a chapter parsing rule."""

    def __init__(self, rules: list[str], current_index: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("章节规则")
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
        _localize_buttons(buttons)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_selected_index(self) -> int:
        return self.list_widget.currentRow()

class SettingsDialog(QDialog):
    """Settings dialog with font, size, colors, and hotkey controls."""

    def __init__(self, settings_controller, preset_store, parent=None,
                 update_service=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(400)
        self.settings_controller = settings_controller
        self.preset_store = preset_store
        self.update_service = update_service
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
        form.addRow("字体:", self.font_combo)

        # Font size
        self.size_spin = QSpinBox()
        self.size_spin.setRange(8, 72)
        self.size_spin.setValue(self._current_settings.get("font_size", 18))
        self.size_spin.valueChanged.connect(self._on_size_changed)
        form.addRow("字号:", self.size_spin)

        # Line height
        self.line_height_spin = QDoubleSpinBox()
        self.line_height_spin.setRange(1.0, 3.0)
        self.line_height_spin.setDecimals(2)
        self.line_height_spin.setSingleStep(0.05)
        self.line_height_spin.setValue(
            float(self._current_settings.get("line_height", 1.3))
        )
        self.line_height_spin.valueChanged.connect(self._on_line_height_changed)
        form.addRow("行距:", self.line_height_spin)

        # Mouse wheel scroll distance (lines per notch, converted to pixels)
        self.wheel_lines_spin = QSpinBox()
        self.wheel_lines_spin.setRange(
            WHEEL_SCROLL_LINES_MIN, WHEEL_SCROLL_LINES_MAX
        )
        self.wheel_lines_spin.setValue(
            int(
                self._current_settings.get(
                    "wheel_scroll_lines", DEFAULT_WHEEL_SCROLL_LINES
                )
            )
        )
        self.wheel_lines_spin.valueChanged.connect(
            self._on_wheel_lines_changed
        )
        form.addRow("每次滚轮行数:", self.wheel_lines_spin)

        # Text color
        self.text_color_btn = QPushButton()
        self._text_color = self._current_settings.get("text_color", "#111111")
        self._update_color_button(self.text_color_btn, self._text_color)
        self.text_color_btn.clicked.connect(self._pick_text_color)
        form.addRow("文字颜色:", self.text_color_btn)

        # Background color (window frame background, live preview)
        self.bg_color_btn = QPushButton()
        self._bg_color = self._current_settings.get("bg_color", "#FFFFFF")
        self._update_color_button(self.bg_color_btn, self._bg_color)
        self.bg_color_btn.clicked.connect(self._pick_bg_color)
        form.addRow("背景颜色:", self.bg_color_btn)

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
        form.addRow("窗口透明度:", opacity_layout)

        # Auto-hide on mouse leave checkbox
        self.auto_hide_checkbox = QCheckBox("鼠标离开窗口时自动隐藏")
        self.auto_hide_checkbox.setChecked(
            self._current_settings.get("auto_hide_enabled", False)
        )
        self.auto_hide_checkbox.stateChanged.connect(self._on_auto_hide_changed)
        form.addRow("自动隐藏:", self.auto_hide_checkbox)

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

        # 更新 group (only when a service is wired in by MainWindow)
        update_group = self._build_update_group()
        if update_group is not None:
            general_layout.addWidget(update_group)

        # Preview area
        preview_label = QLabel("预览:")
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
        _localize_buttons(buttons)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _update_color_button(self, btn, color):
        btn.setStyleSheet(f"background-color: {color}; min-width: 60px;")
        btn.setText(color)

    def _update_preview(self):
        from ..style import wrap_html_with_style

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
            "<tr><td class='key'>Ctrl+L</td><td>书库列表（双击打开；显示进度，可重命名）</td></tr>"
            "<tr><td class='key'>Ctrl+P</td><td>打开设置</td></tr>"
            "<tr><td class='key'>Ctrl+I</td><td>章节列表</td></tr>"
            "<tr><td class='key'>Ctrl+U</td><td>切换章节拆分规则（绑定到当前书）</td></tr>"
            "<tr><td class='key'>← / →</td><td>上一章 / 下一章</td></tr>"
            "<tr><td class='key'>Ctrl+F</td><td>搜索（范围：当前章节 / 全书；输入即搜）</td></tr>"
            "<tr><td class='key'>回车</td><td>向下翻页 80%（只向下；章末停在原地）</td></tr>"
            "<tr><td class='key'>搜索框内回车</td><td>搜索：下一条（Shift+回车 / F3 / Shift+F3 同义）</td></tr>"
            "<tr><td class='key'>Esc</td><td>搜索：关闭并清除高亮</td></tr>"
            "<tr><td class='key'>S</td><td>自动滚动开关（章末自动跳下一章）</td></tr>"
            "<tr><td class='key'>+ / -</td><td>自动滚动加速 / 减速</td></tr>"
            "<tr><td class='key'>Ctrl+T</td><td>添加书签</td></tr>"
            "<tr><td class='key'>Ctrl+Shift+T</td><td>书签列表（双击跳转，跨书自动切书，可重命名）</td></tr>"
            "<tr><td class='key'>Ctrl+B</td><td>显示 / 隐藏窗口（全局热键，固定不可自定义）</td></tr>"
            "<tr><td class='key'>Ctrl+D</td><td>阅读统计（今天 / 最近 7 天 / 总计 + 书目排行）</td></tr>"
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

    def _on_wheel_lines_changed(self, value):
        # Applied on OK (like the rest of the dialog's non-preview settings).
        self._current_settings["wheel_scroll_lines"] = int(value)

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
        self.wheel_lines_spin.setValue(
            int(
                self._current_settings.get(
                    "wheel_scroll_lines", DEFAULT_WHEEL_SCROLL_LINES
                )
            )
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

    # ---- update group ------------------------------------------------------

    def _build_update_group(self):
        """更新 group: mode picker + manual check; absent without a service."""
        svc = self.update_service
        if svc is None:
            return None

        group = QGroupBox("更新")
        layout = QVBoxLayout(group)

        self.mode_combo = QComboBox()
        for label, data in [
            ("关闭更新", "off"),
            ("提示一键更新", "notify"),
            ("静默自动", "auto"),
        ]:
            self.mode_combo.addItem(label, data)
        idx = self.mode_combo.findData(svc.mode())
        self.mode_combo.setCurrentIndex(idx if idx >= 0 else 1)
        self.mode_combo.currentIndexChanged.connect(self._on_update_mode_changed)
        layout.addWidget(self.mode_combo)

        btn_row = QHBoxLayout()
        self.check_now_btn = QPushButton("立即检查更新")
        self.check_now_btn.clicked.connect(svc.manual_check)
        btn_row.addWidget(self.check_now_btn)
        # Real click target for the "发现新版本（点击更新）" state: the tray
        # menu carries the same action, but the dialog must be self-sufficient
        # (v0.4.1 user report: the status text is not clickable).
        self.update_now_btn = QPushButton("立即更新")
        self.update_now_btn.setEnabled(False)  # enabled only when available
        self.update_now_btn.clicked.connect(svc.start_update)
        btn_row.addWidget(self.update_now_btn)
        # Swap done: one click relaunches the new exe (auto mode does this
        # by itself via restart_requested).
        self.restart_now_btn = QPushButton("立即重启生效")
        self.restart_now_btn.setEnabled(False)  # enabled only when ready
        self.restart_now_btn.clicked.connect(svc.request_restart)
        btn_row.addWidget(self.restart_now_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        # 下载进度（v0.4.4）：仅设置页内可见（隐身契约）；total 未知转忙碌
        self.update_progress_bar = QProgressBar()
        self.update_progress_bar.hide()
        layout.addWidget(self.update_progress_bar)

        self.update_result_label = QLabel(
            f"当前版本 v{APP_VERSION} · "
            f"<a href='{RELEASES_PAGE_URL}'>查看发布页</a>"
        )
        self.update_result_label.setOpenExternalLinks(True)
        self.update_result_label.setWordWrap(True)
        layout.addWidget(self.update_result_label)

        # Receiver context = this dialog: connection dies with the dialog.
        svc.state_changed.connect(self._on_update_state_changed)
        svc.download_progress.connect(self._on_download_progress)
        # 打开对话框即回放服务当前状态与进度（修"关页后看不到进度"缺口）
        self._on_update_state_changed(svc.state, svc.last_text)
        if svc.state == "downloading":
            self._on_download_progress(*svc.last_progress)
        return group

    def _on_update_mode_changed(self, index) -> None:
        if self.update_service is None:
            return
        data = self.mode_combo.itemData(index)
        if data:
            self.update_service.set_mode(str(data))

    def _on_update_state_changed(self, state: str, text: str) -> None:
        self.update_result_label.setText(text)
        self.update_now_btn.setEnabled(state == "available")
        self.restart_now_btn.setEnabled(state == "ready")
        # 进度条只在下载阶段显示
        if state == "downloading":
            self.update_progress_bar.show()
        else:
            self.update_progress_bar.hide()

    def _on_download_progress(self, done: int, total: int) -> None:
        """下载进度：total 已知显示百分比，未知转忙碌指示（setRange(0,0)）。"""
        if total > 0:
            self.update_progress_bar.setRange(0, 100)
            self.update_progress_bar.setValue(min(100, round(done * 100 / total)))
        else:
            self.update_progress_bar.setRange(0, 0)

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
        _localize_buttons(buttons)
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
    to persist via ProgressStore.remove_bookmark(). Renames are recorded in
    `renamed` as (path_str, bookmark_id, new_name) triples; both removals
    and renames are applied by the caller even when the dialog is cancelled.
    """

    def __init__(
        self,
        bookmarks: List[Tuple[str, Dict[str, Any]]],
        parent=None,
        title_for_path: Optional[Callable[[str], str]] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle("书签")
        self.resize(460, 420)
        self._entries: List[Tuple[str, Dict[str, Any]]] = list(bookmarks)
        self.removed: List[Tuple[str, str]] = []
        self.renamed: List[Tuple[str, str, str]] = []
        self._title_for_path = title_for_path

        layout = QVBoxLayout(self)

        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget)

        for book_path, bookmark in self._entries:
            self.list_widget.addItem(self._make_item(book_path, bookmark))

        self.list_widget.itemDoubleClicked.connect(self.accept)

        self._shortcut_enter = QShortcut(QKeySequence(Qt.Key_Return), self)
        self._shortcut_enter.activated.connect(self.accept)

        actions = QHBoxLayout()
        self.rename_btn = QPushButton("重命名")
        self.rename_btn.clicked.connect(self._rename_selected)
        self.delete_btn = QPushButton("删除")
        self.delete_btn.clicked.connect(self._delete_selected)
        actions.addWidget(self.rename_btn)
        actions.addWidget(self.delete_btn)
        layout.addLayout(actions)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        _localize_buttons(buttons)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _book_title(self, book_path: str) -> str:
        if self._title_for_path is not None:
            try:
                title = str(self._title_for_path(book_path)).strip()
                if title:
                    return title
            except Exception:
                pass
        return Path(book_path).stem

    def _format_text(self, book_path: str, bookmark: Dict[str, Any]) -> str:
        name = str(bookmark.get("name", ""))
        chapter_title = str(bookmark.get("chapter_title", ""))
        ratio = float(bookmark.get("scroll_ratio", 0.0))
        return (
            f"{name} — {self._book_title(book_path)} · {chapter_title} · "
            f"{round(ratio * 100)}%"
        )

    def _make_item(self, book_path: str, bookmark: Dict[str, Any]) -> QListWidgetItem:
        """Build one list row; disable it when the book file is gone."""
        item = QListWidgetItem(self._format_text(book_path, bookmark))
        if not Path(book_path).exists():
            item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            item.setToolTip("文件不存在")
        return item

    def _rename_selected(self) -> None:
        """Rename the selected (enabled) bookmark; caller persists the change."""
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self._entries):
            return
        item = self.list_widget.item(row)
        if item is None or not (item.flags() & Qt.ItemIsEnabled):
            return
        book_path, bookmark = self._entries[row]
        current = str(bookmark.get("name", ""))
        new_name, ok = QInputDialog.getText(
            self, "重命名书签", "书签名称：", text=current
        )
        new_name = str(new_name).strip()
        if not ok or not new_name or new_name == current:
            return
        bookmark["name"] = new_name
        self.renamed.append((book_path, str(bookmark.get("id", "")), new_name))
        item.setText(self._format_text(book_path, bookmark))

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



class BookListDialog(QDialog):
    """Dialog listing library books; double-click / Enter opens the selection.

    Rows come from ``library.build_book_rows``. Entries whose file is missing
    are disabled (greyed, tooltip "文件不存在"). Removals are recorded in
    ``removed`` as path strings; renames are recorded in ``renamed`` as
    (path_str, new_title) pairs for the caller to persist via LibraryStore.
    Both removals and renames are applied even when the dialog is cancelled.
    """

    def __init__(self, rows: List[Dict[str, Any]], parent=None):
        super().__init__(parent)
        self.setWindowTitle("书库")
        self.resize(460, 420)
        self._rows: List[Dict[str, Any]] = list(rows)
        self.removed: List[str] = []
        self.renamed: List[Tuple[str, str]] = []

        layout = QVBoxLayout(self)

        self.list_widget = QListWidget()
        layout.addWidget(self.list_widget)

        for row in self._rows:
            self.list_widget.addItem(self._make_item(row))

        # Preselect the first (most recently opened) row so Enter/double-click
        # works immediately, mirroring ChapterListDialog's behavior.
        if self.list_widget.count() > 0:
            self.list_widget.setCurrentRow(0)

        self.list_widget.itemDoubleClicked.connect(self.accept)

        self._shortcut_enter = QShortcut(QKeySequence(Qt.Key_Return), self)
        self._shortcut_enter.activated.connect(self.accept)

        actions = QHBoxLayout()
        self.rename_btn = QPushButton("重命名")
        self.rename_btn.clicked.connect(self._rename_selected)
        self.remove_btn = QPushButton("从书库移除")
        self.remove_btn.clicked.connect(self._remove_selected)
        actions.addWidget(self.rename_btn)
        actions.addWidget(self.remove_btn)
        layout.addLayout(actions)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        _localize_buttons(buttons)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    @staticmethod
    def _format_text(row: Dict[str, Any]) -> str:
        title = str(row.get("title", ""))
        ratio = float(row.get("scroll_ratio", 0.0))
        chapter_index = int(row.get("chapter_index", 0))
        suffix = f" · 已读 {round(ratio * 100)}%（第 {chapter_index + 1} 章）"
        return f"{title}{suffix}"

    @classmethod
    def _make_item(cls, row: Dict[str, Any]) -> QListWidgetItem:
        """Build one list row; disable it when the book file is gone."""
        item = QListWidgetItem(cls._format_text(row))
        if not bool(row.get("exists", False)):
            item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            item.setToolTip("文件不存在")
        return item

    def _rename_selected(self) -> None:
        """Rename the selected (enabled) book; caller persists the change."""
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self._rows):
            return
        item = self.list_widget.item(row)
        if item is None or not (item.flags() & Qt.ItemIsEnabled):
            return
        entry = self._rows[row]
        current = str(entry.get("title", ""))
        new_title, ok = QInputDialog.getText(
            self, "重命名书籍", "书名：", text=current
        )
        new_title = str(new_title).strip()
        if not ok or not new_title or new_title == current:
            return
        entry["title"] = new_title
        self.renamed.append((str(entry.get("path", "")), new_title))
        item.setText(self._format_text(entry))

    def _remove_selected(self) -> None:
        """Forget the selected (enabled) book; the caller persists the change."""
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self._rows):
            return
        item = self.list_widget.item(row)
        if item is None or not (item.flags() & Qt.ItemIsEnabled):
            return
        path_str = str(self._rows[row].get("path", ""))
        self.list_widget.takeItem(row)
        self._rows.pop(row)
        self.removed.append(path_str)

    def get_selected_path(self) -> Optional[str]:
        """Return the selected (enabled) book path, or None when unusable."""
        row = self.list_widget.currentRow()
        if row < 0 or row >= len(self._rows):
            return None
        item = self.list_widget.item(row)
        if item is None or not (item.flags() & Qt.ItemIsEnabled):
            return None
        return str(self._rows[row].get("path", ""))


class StatsDialog(QDialog):
    """Reading statistics: today / trailing week / total + per-book ranking.

    ``summary`` is ``StatsStore.summary()``; book titles resolve through the
    library store, falling back to the file name for unregistered books.
    """

    def __init__(self, summary: Dict[str, Any], library_store: Any, parent=None):
        super().__init__(parent)
        self.setWindowTitle("阅读统计")
        self.setMinimumSize(420, 320)

        layout = QVBoxLayout(self)

        def _minutes(seconds: Any) -> str:
            return f"{float(seconds) / 60:.1f}"

        today = _minutes(summary.get("today_seconds", 0.0))
        week = _minutes(summary.get("week_seconds", 0.0))
        total = _minutes(summary.get("total_seconds", 0.0))

        rows = []
        for book in summary.get("books", [])[:10]:
            path = str(book.get("path", ""))
            meta = library_store.get_book(Path(path)) if path else None
            title = str((meta or {}).get("title") or Path(path).stem or path)
            rows.append(
                f"<tr><td>{title}</td>"
                f"<td style='text-align: right;'>{_minutes(book.get('seconds', 0.0))} 分钟</td></tr>"
            )

        table = ""
        if rows:
            table = (
                "<h3>书目排行（Top 10）</h3>"
                "<table cellpadding='4'>"
                "<tr><td style='font-weight: bold;'>书名</td>"
                "<td style='font-weight: bold;'>累计时长</td></tr>"
                + "".join(rows)
                + "</table>"
            )

        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(False)
        self.browser.setHtml(
            "<html><head><style>"
            "body { font-size: 13px; }"
            "h3 { margin-bottom: 4px; }"
            "td { padding: 3px 10px; }"
            "</style></head><body>"
            "<h3>阅读时长</h3>"
            "<table cellpadding='4'>"
            f"<tr><td>今天</td><td style='font-weight: bold;'>{today} 分钟</td></tr>"
            f"<tr><td>最近 7 天</td><td style='font-weight: bold;'>{week} 分钟</td></tr>"
            f"<tr><td>总计</td><td style='font-weight: bold;'>{total} 分钟</td></tr>"
            "</table>"
            + table
            + "</body></html>"
        )
        layout.addWidget(self.browser)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
