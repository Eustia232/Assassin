"""MainWindow orchestration and the application entry point."""

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QObject, QProcess, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QGuiApplication,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QVBoxLayout,
    QAbstractSpinBox,
    QComboBox,
    QLineEdit,
    QPlainTextEdit,
    QTextEdit,
)

from .. import updater
from ..app_paths import get_app_dir, get_data_dir
from ..auto_scroll import AutoScroller
from ..hotkey_manager import HotkeyManager
from .theme import build_app_qss, is_dark_color
from ..library import LibraryStore, build_book_rows
from ..presets import PresetStore, clamp_to_screen
from ..progress import ProgressStore
from ..reader import ReaderCore, render_chapter_html
from ..reading_state import ReadingState, pick_restore_position
from ..regex_rules import DEFAULT_CHAPTER_REGEX, list_rule_files, load_rule_pattern
from ..settings_controller import SettingsController
from ..settings_store import SettingsStore
from ..single_instance import SingleInstance
from ..stats import StatsStore
from ..text_search import (
    SCOPE_BOOK,
    SCOPE_CHAPTER,
    TextMatch,
    build_lowered_cache,
    find_matches,
)
from .update_service import UpdateService

from .dialogs import (
    AddBookmarkDialog,
    BookListDialog,
    BookmarkListDialog,
    ChapterListDialog,
    RuleListDialog,
    SettingsDialog,
    StatsDialog,
)
from .widgets import QtReaderView, SearchBar, TitleBar, TransparentFrame


class _HotkeyBridge(QObject):
    """Moves keyboard-listener callbacks onto the GUI thread."""

    activated = Signal()


class MainWindow(QMainWindow):
    def __init__(
        self,
        settings_path: Optional[Path] = None,
        single_instance: Optional[Any] = None,
    ):
        super().__init__()
        self._geometry_save_enabled = False
        self._restarting_for_update = False
        self._single_instance = single_instance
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
        self.library_store = LibraryStore()
        self.stats_store = StatsStore()
        self._current_file: Optional[Path] = None  # Track currently opened file

        # Reset auto-hide on each startup (opacity is restored from saved value)
        self.settings_store.save({"auto_hide_enabled": False}, debounce_ms=0)

        # Self-heal a swap that crashed between backup and move (no-op when
        # healthy); then drop a superseded backup once the exe is in place.
        try:
            updater.restore_backup_if_missing(app_dir)
            updater.cleanup_stale_backup(app_dir)
        except Exception:
            pass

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
        # Per-chapter lowercase cache for whole-book search; rebuilt whenever
        # chapters are re-parsed (book open / rule switch). See text_search.
        self._lowered_cache: List[str] = []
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
        # Debounced position save while scrolling (an unclean exit must not
        # lose a whole session of reading position).
        self.reader_view.widget.verticalScrollBar().valueChanged.connect(
            self._schedule_reading_save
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

        # 翻页键（主回车）：向下翻 80% 视口；搜索输入框聚焦时保持搜索语义
        self._shortcut_page_down = QShortcut(QKeySequence(Qt.Key_Return), self)
        self._shortcut_page_down.activated.connect(self._on_return_key)

        # Chapter list shortcut (Ctrl+I)
        self._shortcut_toc = QShortcut(QKeySequence("Ctrl+I"), self)
        self._shortcut_toc.activated.connect(self.open_chapter_list)

        # Chapter rule selector shortcut (Ctrl+U)
        self._shortcut_rules = QShortcut(QKeySequence("Ctrl+U"), self)
        self._shortcut_rules.activated.connect(self.open_rule_selector)

        # Book library list (Ctrl+L)
        self._shortcut_library = QShortcut(QKeySequence("Ctrl+L"), self)
        self._shortcut_library.activated.connect(self.open_book_list)

        # Always-on-top toggle (Ctrl+Y)
        self._shortcut_on_top = QShortcut(QKeySequence("Ctrl+Y"), self)
        self._shortcut_on_top.activated.connect(self.toggle_always_on_top)

        # Reading statistics (Ctrl+D): 1 s beat accumulates, 30 s batch flush
        self._stats_buffer_seconds: float = 0.0
        self._stats_timer = QTimer(self)
        self._stats_timer.setInterval(1000)
        self._stats_timer.timeout.connect(self._stats_tick)
        self._stats_timer.start()

        self._shortcut_stats = QShortcut(QKeySequence("Ctrl+D"), self)
        self._shortcut_stats.activated.connect(self.open_stats_dialog)

        # Bookmarks: T adds one at the current position, Ctrl+Shift+B lists all
        self._shortcut_add_bookmark = QShortcut(QKeySequence("Ctrl+T"), self)
        self._shortcut_add_bookmark.activated.connect(self._add_bookmark)

        self._shortcut_bookmark_list = QShortcut(QKeySequence("Ctrl+Shift+T"), self)
        self._shortcut_bookmark_list.activated.connect(self._open_bookmark_list)

        # Auto-scroll: S toggles, +/- adjust speed (persisted via settings)
        self._auto_scroller = AutoScroller(
            speed_px_per_s=float(
                self.settings_store.get().get("auto_scroll_speed", 40)
            )
        )
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(100)  # 10 Hz stepper
        self._scroll_timer.timeout.connect(self._auto_scroll_tick)

        self._shortcut_auto_scroll = QShortcut(QKeySequence(Qt.Key_S), self)
        self._shortcut_auto_scroll.activated.connect(self._toggle_auto_scroll)

        self._shortcut_scroll_faster = QShortcut(QKeySequence(Qt.Key_Plus), self)
        self._shortcut_scroll_faster.activated.connect(
            lambda: self._adjust_auto_scroll_speed(+10)
        )
        self._shortcut_scroll_faster_eq = QShortcut(QKeySequence(Qt.Key_Equal), self)
        self._shortcut_scroll_faster_eq.activated.connect(
            lambda: self._adjust_auto_scroll_speed(+10)
        )
        self._shortcut_scroll_slower = QShortcut(QKeySequence(Qt.Key_Minus), self)
        self._shortcut_scroll_slower.activated.connect(
            lambda: self._adjust_auto_scroll_speed(-10)
        )

        # Apply window opacity (restore saved value)
        _saved_opacity = self.settings_store.get().get("window_opacity", 100)
        self.set_window_opacity(_saved_opacity)

        # Self-update (silent notify model). By user decision the app ships
        # WITHOUT a tray icon: the settings dialog is the sole update
        # surface, and no windows/balloons ever appear.
        self.update_service = UpdateService(app_dir, self.settings_store)
        self.update_service.restart_requested.connect(self._restart_for_update)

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
        self._hotkey_bridge = _HotkeyBridge(self)
        self._hotkey_bridge.activated.connect(
            self._toggle_visibility, Qt.ConnectionType.QueuedConnection
        )
        self.hotkey_manager.register_hotkey(
            "Ctrl+B", self._hotkey_bridge.activated.emit
        )

        # Link settings controller to view
        self.settings_controller.set_view(self.reader_view)
        self.settings_controller.apply_settings_to_view()

        # Auto-save reading state every 60 seconds
        self._auto_save_timer = QTimer(self)
        self._auto_save_timer.setInterval(60000)  # 60 seconds
        self._auto_save_timer.timeout.connect(self._save_reading_state)
        self._auto_save_timer.start()

        # Scroll-position debounce timer (see valueChanged wiring above).
        self._reading_save_timer = QTimer(self)
        self._reading_save_timer.setSingleShot(True)
        self._reading_save_timer.setInterval(800)
        self._reading_save_timer.timeout.connect(self._save_reading_state)

        # Layout-aware scroll restore: a single 100ms shot can run before the
        # document has been laid out (maximum() still 0) and silently drop
        # the restored position on large chapters.
        self._pending_scroll_restore: Optional[Dict[str, Any]] = None
        self._scroll_restore_timer = QTimer(self)
        self._scroll_restore_timer.setSingleShot(True)
        self._scroll_restore_timer.setInterval(50)
        self._scroll_restore_timer.timeout.connect(
            self._apply_pending_scroll_restore
        )

        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._save_reading_state)

        # Persist geometry shortly after a move/resize so the last position is
        # already on disk even if the process ends without closeEvent.
        self._geometry_save_timer = QTimer(self)
        self._geometry_save_timer.setSingleShot(True)
        self._geometry_save_timer.setInterval(400)
        self._geometry_save_timer.timeout.connect(self._save_reading_state)

        # Always-on-top must be applied before restoring geometry: changing
        # the flag can recreate the native window and reset its geometry on
        # some platforms, so the saved position has to be applied afterwards.
        if self.settings_store.get().get("window_on_top", False):
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)

        # Restore last reading state
        self._restore_reading_state()
        self._geometry_save_enabled = True
        if not self._current_file:
            self._show_welcome_message()
        # Chrome theme for the restored background color
        self._apply_theme()

        # Silent background update check (frozen builds only; inert in dev)
        self.update_service.startup_check()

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
        # Chrome (title bar / search bar / dialogs) follows the background's
        # lightness so a dark reading theme gets dark chrome.
        self._apply_theme()

    def _apply_theme(self) -> None:
        """Apply the application-wide chrome theme for the current bg color."""
        app = QApplication.instance()
        if app is None:
            return
        bg = self.settings_store.get().get("bg_color", "#FFFFFF")
        app.setStyleSheet(build_app_qss(is_dark_color(bg)))

    def _apply_always_on_top(self, on_top: bool) -> None:
        """Apply the WindowStaysOnTopHint flag, preserving visibility+geometry.

        setWindowFlag hides the widget as a side effect (probe-verified on
        Qt 6) and re-creates the native window, resetting geometry and the
        z-order: snapshot the visible state BEFORE the flag change, then
        show + restore geometry + raise afterwards. Skipping the show left
        the reader "hidden" until the next Ctrl+B on real Windows.
        """
        was_visible = self.isVisible()
        geo = self.geometry()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, on_top)
        if was_visible:
            self.show()
            self.setGeometry(geo)
            self.raise_()

    def toggle_always_on_top(self) -> None:
        """Ctrl+Y: toggle always-on-top and persist the preference.

        Reads the controller's in-memory settings, not the store: the store
        only receives update_setting writes after the 200 ms debounce, so a
        quick double-press must see the controller's immediate value or the
        second press would compute the same on_top=True again.
        """
        on_top = not bool(
            self.settings_controller.get_settings().get("window_on_top", False)
        )
        self._apply_always_on_top(on_top)
        self.settings_controller.update_setting("window_on_top", on_top)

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
        self._cancel_scroll_restore()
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
        self._lowered_cache = build_lowered_cache(self.reader_core.chapters)
        self._current_file = path
        # Register/refresh the book in the library (drives Ctrl+L recency order)
        self.library_store.add_book(path)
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
            self._request_scroll_restore(ratio=target_ratio)

    def _update_title_bar(self) -> None:
        """Update title bar: bold book name + muted chapter/scroll status."""
        if not self._current_file:
            self._title_bar.title_label.setText("<b>Reader</b>")
            self._title_bar.status_label.setText("")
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

        self._title_bar.title_label.setText(f"<b>{self._current_file.stem}</b>")
        if total > 1:
            self._title_bar.status_label.setText(
                f"[{current}/{total}] {percentage}%"
            )
        else:
            self._title_bar.status_label.setText(f"{percentage}%")

    def _reload_chapter_view(self) -> None:
        """Render the current chapter and re-apply style + title bar text.

        Extracted from the repeated four-line sequence that previously
        appeared verbatim in chapter navigation, dialogs, rule switching,
        bookmark jumps and search-bar close.
        """
        self.reader_view.set_content(self.reader_core.get_current_chapter_html())
        self.settings_controller.apply_settings_to_view()
        self._update_title_bar()

    def go_next_chapter(self) -> bool:
        """Navigate to next chapter. Returns True when the chapter changed."""
        if self.reader_core.next_chapter():
            self._cancel_scroll_restore()
            self._reload_chapter_view()
            # Scroll to top of new chapter
            self.reader_view.widget.verticalScrollBar().setValue(0)
            # Keep an open search bar consistent with the new chapter
            self._refresh_search_after_chapter_change()
            # Save reading state after chapter change
            self._save_reading_state()
            return True
        return False

    def go_prev_chapter(self) -> None:
        """Navigate to previous chapter."""
        if self.reader_core.prev_chapter():
            self._cancel_scroll_restore()
            self._reload_chapter_view()
            # Scroll to top of new chapter
            self.reader_view.widget.verticalScrollBar().setValue(0)
            # Keep an open search bar consistent with the new chapter
            self._refresh_search_after_chapter_change()
            # Save reading state after chapter change
            self._save_reading_state()

    # ---- Paging (主回车：向下翻 80%，只向下；章末停在原地) ----

    def _on_return_key(self) -> None:
        """回车分流：搜索输入框聚焦时保持搜索语义，否则向下翻页。

        窗口级 Return 快捷键会先于 returnPressed 吃掉按键，因此焦点在
        搜索输入框时必须显式转调 _on_search_return，搜索行为才不回退。
        """
        if QApplication.focusWidget() is self.search_bar._query_edit:
            self._on_search_return()
            return
        self._page_down()

    def _page_down(self) -> None:
        """向下翻页 80% 视口（pageStep 是滚动条自身的一页定义）。

        只向下：章末（value 已到底）与无书/内容不足一屏（maximum<=0）
        都原地不动，不滚章（用户决策，2026-12-17）。
        """
        bar = self.reader_view.widget.verticalScrollBar()
        maximum = bar.maximum()
        if maximum <= 0:
            return
        step = max(1, round(bar.pageStep() * 0.8))
        bar.setValue(min(maximum, bar.value() + step))

    # ---- Auto-scroll (S toggle, +/- speed, chapter-end advance) ----

    def _focus_in_editable(self) -> bool:
        """True when an editable widget has focus (S must not hijack typing)."""
        fw = QApplication.focusWidget()
        return isinstance(
            fw,
            (QLineEdit, QComboBox, QAbstractSpinBox, QTextEdit, QPlainTextEdit),
        )

    def _toggle_auto_scroll(self) -> None:
        """S: start/stop the auto-scroll stepper."""
        if self._scroll_timer.isActive():
            self._stop_auto_scroll()
            return
        if self._focus_in_editable():
            return
        if not self._current_file or not self.reader_core.chapters:
            return
        self._auto_scroller.reset()
        self._scroll_timer.start()

    def _stop_auto_scroll(self) -> None:
        self._scroll_timer.stop()

    def _adjust_auto_scroll_speed(self, delta: int) -> None:
        """+/-: change speed by delta px/s and persist the new value."""
        self._auto_scroller.speed += delta
        self.settings_controller.update_setting(
            "auto_scroll_speed", int(self._auto_scroller.speed)
        )

    def _auto_scroll_tick(self) -> None:
        """10 Hz stepper: scroll, and roll into the next chapter at the end."""
        if (
            self._dialog_open
            or self._search_bar_active
            or not self.isVisible()
            or self.isMinimized()
        ):
            return
        bar = self.reader_view.widget.verticalScrollBar()
        delta = self._auto_scroller.tick(self._scroll_timer.interval() / 1000.0)
        if delta <= 0:
            return
        if bar.value() + delta >= bar.maximum():
            # Chapter end (or a chapter that fits the window): advance and keep
            # reading; stop after the last chapter.
            if self.go_next_chapter():
                self._auto_scroller.reset()
                return
            self._stop_auto_scroll()
            return
        bar.setValue(bar.value() + delta)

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
            self.reader_core.chapters,
            query,
            scope,
            current,
            lowered_texts=self._lowered_cache,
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
                    find_matches(
                        self.reader_core.chapters,
                        query,
                        SCOPE_BOOK,
                        current,
                        lowered_texts=self._lowered_cache,
                    )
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
        self._cancel_scroll_restore()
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
        self._cancel_scroll_restore()
        self._reload_chapter_view()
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
                progress = self.progress_store.get_progress(last_file)
                position = pick_restore_position(state, progress)
                chapter = int(position["chapter_index"] or 0)
                ratio = position["scroll_ratio"]
                if ratio is not None:
                    self.open_text_file(last_file, jump=(chapter, float(ratio)))
                else:
                    self.open_text_file(last_file, jump=(chapter, 0.0))
                    px = int(position["scroll_position"] or 0)
                    if px > 0:
                        # Legacy reading_state without ratio: restore pixels.
                        self._request_scroll_restore(px=px)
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
                "章节规则",
                "assets/regex 目录下没有规则文件。",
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
                        "章节规则",
                        "所选规则无效或为空，已回退到默认规则。",
                    )
                    pattern = DEFAULT_CHAPTER_REGEX
                    if selected != "默认.txt":
                        selected = "默认.txt"
                if self._current_file:
                    self._cancel_scroll_restore()
                    self.reader_core.load_txt(self._current_file, chapter_pattern=pattern)
                    self._lowered_cache = build_lowered_cache(self.reader_core.chapters)
                    self._reload_chapter_view()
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

    # ---- Layout-aware scroll restore -------------------------------------

    def _request_scroll_restore(
        self, ratio: Optional[float] = None, px: Optional[int] = None
    ) -> None:
        """Schedule restoring the scroll position once the layout is ready.

        The QTextBrowser lays out a freshly set document lazily. A single
        fixed-delay shot can run while ``maximum()`` is still 0 (or only
        partially computed) and silently clamp the restored position. Poll
        until the range exists and stops growing, then apply it.
        """
        if ratio is None and px is None:
            return
        self._pending_scroll_restore = {
            "file": self._current_file,
            "chapter": (
                self.reader_core.current_index if self.reader_core.chapters else 0
            ),
            "ratio": None if ratio is None else max(0.0, min(1.0, float(ratio))),
            "px": None if px is None else int(px),
            "tries": 0,
            "last_max": -1,
            "applied": False,
        }
        self._scroll_restore_timer.start()

    def _cancel_scroll_restore(self) -> None:
        self._pending_scroll_restore = None
        timer = getattr(self, "_scroll_restore_timer", None)
        if timer is not None:
            timer.stop()

    def _apply_pending_scroll_restore(self) -> None:
        pending = getattr(self, "_pending_scroll_restore", None)
        if pending is None:
            return
        current_chapter = (
            self.reader_core.current_index if self.reader_core.chapters else 0
        )
        if (
            self._current_file != pending["file"]
            or current_chapter != pending["chapter"]
        ):
            self._pending_scroll_restore = None
            return
        pending["tries"] += 1
        if pending["tries"] > 60:  # ~3 s of retries, then give up quietly
            self._pending_scroll_restore = None
            return
        bar = self.reader_view.widget.verticalScrollBar()
        maximum = bar.maximum()
        if maximum > 0 and maximum == pending["last_max"] and pending["applied"]:
            self._pending_scroll_restore = None
            return
        if maximum <= 0:
            self._scroll_restore_timer.start()
            return
        if pending["ratio"] is not None:
            target = round(pending["ratio"] * maximum)
        else:
            target = min(int(pending["px"]), maximum)
        bar.setValue(target)
        pending["applied"] = True
        pending["last_max"] = maximum
        self._scroll_restore_timer.start()

    def _schedule_reading_save(self) -> None:
        """Debounce-persist the reading position while scrolling."""
        if not self._geometry_save_enabled:
            return
        self._reading_save_timer.start()

    def _current_scroll_ratio(self) -> float:
        """Current scroll position as a 0..1 ratio (0.0 when there is nothing to scroll)."""
        scrollbar = self.reader_view.widget.verticalScrollBar()
        maximum = scrollbar.maximum()
        if maximum == 0:
            return 0.0
        return scrollbar.value() / maximum

    def _save_reading_state(self) -> None:
        """Save current reading state."""
        if self._restarting_for_update:
            return
        scroll_pos = self.reader_view.widget.verticalScrollBar().value()
        chapter_idx = self.reader_core.current_index if self.reader_core.chapters else 0
        self.reading_state.save_state(
            file_path=self._current_file,
            chapter_index=chapter_idx,
            scroll_position=scroll_pos,
            scroll_ratio=self._current_scroll_ratio(),
            window_geometry=self._current_window_geometry(),
        )
        # Per-book progress persistence (skipped when no book is open)
        if self._current_file:
            self.progress_store.save_progress(
                self._current_file, chapter_idx, self._current_scroll_ratio()
            )

    def _current_window_geometry(self) -> Dict[str, int]:
        """Geometry to persist, using the normal rect while minimized/maximized."""
        if self.isMinimized() or self.isMaximized():
            geo = self.normalGeometry()
            if not geo.isValid():
                geo = self.geometry()
        else:
            geo = self.geometry()
        return {
            "x": geo.x(),
            "y": geo.y(),
            "width": geo.width(),
            "height": geo.height(),
        }

    def _schedule_geometry_save(self) -> None:
        if self._geometry_save_enabled:
            self._geometry_save_timer.start()

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self._schedule_geometry_save()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._schedule_geometry_save()

    def closeEvent(self, event):
        """Save reading state when window is closed."""
        self._geometry_save_timer.stop()
        self._reading_save_timer.stop()
        self._scroll_restore_timer.stop()
        self._flush_stats()
        self._save_reading_state()
        super().closeEvent(event)

    def open_settings(self) -> None:
        # Prevent auto-hide while dialog is open
        self._dialog_open = True
        self._auto_hide_timer.stop()
        dlg = SettingsDialog(
            self.settings_controller,
            self.preset_store,
            self,
            update_service=self.update_service,
        )
        if dlg.exec():
            # Dialog accepted - apply opacity from dialog's settings
            opacity = dlg._current_settings.get("window_opacity", 100)
            self.set_window_opacity(opacity)
        self._dialog_open = False

    def open_book_list(self) -> None:
        """Show the library (Ctrl+L); open or forget the selection."""
        rows = build_book_rows(self.library_store, self.progress_store)

        self._dialog_open = True
        self._auto_hide_timer.stop()

        dlg = BookListDialog(rows, self)
        accepted = dlg.exec()

        self._dialog_open = False

        # Removals take effect immediately, even when the dialog is cancelled
        for path_str in dlg.removed:
            self.library_store.remove_book(Path(path_str))

        if accepted:
            selected = dlg.get_selected_path()
            if selected:
                self.open_text_file(Path(selected))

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
                    self._cancel_scroll_restore()
                    self._reload_chapter_view()
                    self.reader_view.widget.verticalScrollBar().setValue(0)
                    self._save_reading_state()
                    self._refresh_search_after_chapter_change()

        self._dialog_open = False

    # ---- Bookmarks (Ctrl+T add / Ctrl+Shift+T list) ----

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
            self._cancel_scroll_restore()
            self._reload_chapter_view()
            self._refresh_search_after_chapter_change()
            self._request_scroll_restore(ratio=scroll_ratio)
            self._save_reading_state()

    def _do_hide(self) -> None:
        try:
            self._geometry_save_timer.stop()
            self._save_reading_state()
            self.hide()
        except Exception:
            pass

    def _restart_for_update(self) -> None:
        """Relaunch the freshly swapped exe, then quit the current (old) one."""
        if self._restarting_for_update:
            return
        try:
            self._geometry_save_timer.stop()
            self._reading_save_timer.stop()
            self._save_reading_state()
        except Exception:
            pass
        # The old process must not save again after the new one starts.
        self._restarting_for_update = True
        guard = self._single_instance
        if guard is not None:
            try:
                guard.release()
            except Exception:
                pass
        try:
            started = QProcess.startDetached(sys.executable, [])
        except Exception:
            started = (False, 0)
        ok = bool(started[0]) if isinstance(started, tuple) else bool(started)
        if ok:
            app = QApplication.instance()
            if app is not None:
                app.quit()
            return
        # Spawn failed: stay runnable and reclaim the single-instance slot.
        self._restarting_for_update = False
        if guard is not None:
            try:
                guard.try_acquire()
            except Exception:
                pass

    def activate_from_secondary(self) -> None:
        """Show and foreground the existing window after a second launch."""
        self._auto_hide_timer.stop()
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def _toggle_visibility(self) -> None:
        if self.isVisible():
            self._geometry_save_timer.stop()
            self._save_reading_state()
            self.hide()
        else:
            self.show()

    # ---- Reading statistics (Ctrl+D) ----

    def _stats_active(self) -> bool:
        """Reading counts while the window is up and the cursor is inside it.

        A globally-hidden (auto-hidden) or minimized window must not
        accumulate time, and neither should a session the mouse has left.
        """
        if not self.isVisible() or self.isMinimized():
            return False
        if self._dialog_open:
            return False
        return self.frameGeometry().contains(QCursor.pos())

    def _stats_tick(self) -> None:
        """1 s beat: accumulate in memory, flush to stats.json in batches."""
        if self._stats_active():
            self._stats_buffer_seconds += 1.0
        if self._stats_buffer_seconds >= 30.0:
            self._flush_stats()

    def _flush_stats(self) -> None:
        """Persist the accumulated seconds to the stats store."""
        if self._stats_buffer_seconds <= 0:
            return
        self.stats_store.record_seconds(self._current_file, self._stats_buffer_seconds)
        self._stats_buffer_seconds = 0.0

    def open_stats_dialog(self) -> None:
        """Show reading statistics (Ctrl+D)."""
        self._flush_stats()
        summary = self.stats_store.summary()

        self._dialog_open = True
        self._auto_hide_timer.stop()

        dlg = StatsDialog(summary, self.library_store, self)
        dlg.exec()

        self._dialog_open = False


def _confirm_replace_hung_instance(instance: SingleInstance) -> bool:
    """Ask whether to terminate an existing instance that never ACKed."""
    box = QMessageBox()
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle("Assassin")
    box.setText("已有一个 Assassin 正在运行，但没有响应唤醒请求。")
    box.setInformativeText(
        "旧进程可能已经卡死。是否结束它并启动新窗口？\n"
        "选择取消后可以稍后重试，或在任务管理器中手动结束旧进程。"
    )
    kill_button = box.addButton(
        "结束旧进程并启动", QMessageBox.ButtonRole.AcceptRole
    )
    box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(kill_button)
    box.exec()
    return box.clickedButton() is kill_button


def run_app():
    app = QApplication.instance() or QApplication([])
    instance = SingleInstance(get_app_dir())
    if not instance.try_acquire():
        if instance.notify_existing():
            return 0
        # The old process may have exited while the ACK timed out.
        if not instance.try_acquire():
            if not _confirm_replace_hung_instance(instance):
                return 0
            instance.terminate_owner()
            if not instance.wait_until_acquired(3000):
                QMessageBox.warning(
                    None,
                    "Assassin",
                    "旧进程没有响应，也无法结束它。\n"
                    "请在任务管理器中结束旧的 Assassin 进程后重试。",
                )
                return 0
    try:
        mw = MainWindow(single_instance=instance)
        instance.activation_requested.connect(mw.activate_from_secondary)
        app.aboutToQuit.connect(instance.release)
        mw.show()
        return app.exec()
    finally:
        instance.release()
