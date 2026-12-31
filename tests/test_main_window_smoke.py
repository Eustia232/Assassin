"""Offscreen MainWindow smokes for the night-shift GUI features.

These pin the behavior of the four GUI features at the MainWindow level, so a
later refactor cannot silently break toggle/flush/advance conditions while all
pure-logic tests stay green. Store paths are patched to tmp_path (Global
Constraint: never instantiate MainWindow against the real app dir).

Runs headless with QT_QPA_PLATFORM=offscreen on Linux; on a real desktop the
briefly-shown frameless test window is expected.
"""

import json

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QKeySequence  # noqa: E402
from PySide6.QtWidgets import QApplication, QLineEdit  # noqa: E402

from src.ui.dialogs import BookListDialog  # noqa: E402


BOOK_CONTENT = "".join(
    f"第{i}章 章节标题\n" + ("滚动正文行。\n" * 400) for i in range(1, 4)
)


class _FakeCursor:
    """Stands in for QCursor inside main_window so the stats tick's
    cursor-inside check is deterministic regardless of the real pointer."""

    pos_result = None

    @classmethod
    def pos(cls):
        return cls.pos_result


@pytest.fixture
def smoke_window(monkeypatch, tmp_path):
    """A MainWindow with all stores pointed at tmp_path and shown."""
    book = tmp_path / "smokebook.txt"
    book.write_text(BOOK_CONTENT, encoding="utf-8")

    for module, names in [
        ("src.ui.main_window", ["get_app_dir", "get_data_dir"]),
        ("src.progress", ["get_app_dir"]),
        ("src.presets", ["get_app_dir"]),
        ("src.library", ["get_app_dir"]),
        ("src.stats", ["get_app_dir"]),
    ]:
        import importlib

        mod = importlib.import_module(module)
        for name in names:
            monkeypatch.setattr(mod, name, lambda: tmp_path)

    from src.gui import MainWindow

    app = QApplication.instance() or QApplication([])
    mw = MainWindow()
    mw.show()
    app.processEvents()

    monkeypatch.setattr(
        "src.ui.main_window.QCursor", _FakeCursor, raising=False
    )
    _FakeCursor.pos_result = mw.frameGeometry().center()

    yield mw, app, book

    mw._stats_buffer_seconds = 0.0  # skip closeEvent flush into tmp store
    mw._scroll_timer.stop()
    mw._stats_timer.stop()


def test_open_book_registers_library_and_dialog_row(smoke_window):
    mw, app, book = smoke_window
    mw.open_text_file(book)
    app.processEvents()

    data = json.loads((book.parent / "library.json").read_text(encoding="utf-8"))
    assert str(book.resolve()) in data
    assert data[str(book.resolve())]["last_opened"]

    rows = __import__("src.library", fromlist=["build_book_rows"]).build_book_rows(
        mw.library_store, mw.progress_store
    )
    dlg = BookListDialog(rows, mw)
    assert dlg.list_widget.count() == 1
    assert dlg.get_selected_path() == str(book.resolve())


def test_open_book_uses_its_own_rule_and_bound_override(smoke_window):
    mw, app, book = smoke_window
    regex_dir = book.parent / "assets" / "regex"
    regex_dir.mkdir(parents=True)
    (regex_dir / "默认.txt").write_text("^(第.*?章|CHAPTER\\s+\\w+)", encoding="utf-8")
    (regex_dir / "booka.txt").write_text("^A$", encoding="utf-8")
    (regex_dir / "bookb.txt").write_text("^B$", encoding="utf-8")
    (regex_dir / "override.txt").write_text("^C$", encoding="utf-8")
    booka = book.parent / "booka.txt"
    booka.write_text("A\none\nA\ntwo", encoding="utf-8")
    bookb = book.parent / "bookb.txt"
    bookb.write_text("B\none\nB\ntwo", encoding="utf-8")

    mw.open_text_file(booka)
    app.processEvents()
    assert mw.reader_core.get_chapter_count() == 2
    mw.open_text_file(bookb)
    app.processEvents()
    assert mw.reader_core.get_chapter_count() == 2

    assert mw.library_store.set_book_rule(booka, "override.txt") is True
    booka.write_text("C\none\nC\ntwo\nC\nthree", encoding="utf-8")
    mw.open_text_file(booka)
    app.processEvents()
    assert mw.reader_core.get_chapter_count() == 3


def test_rule_selector_binds_rule_to_current_book(monkeypatch, smoke_window):
    mw, app, book = smoke_window
    import src.ui.main_window as mwmod

    regex_dir = book.parent / "assets" / "regex"
    regex_dir.mkdir(parents=True)
    (regex_dir / "默认.txt").write_text("^第.*?章", encoding="utf-8")
    (regex_dir / "booka.txt").write_text("^A$", encoding="utf-8")
    (regex_dir / "extra.txt").write_text("^X$", encoding="utf-8")
    booka = book.parent / "booka.txt"
    booka.write_text("A\none\nX\ntwo\nX\nthree", encoding="utf-8")

    class FakeRuleDialog:
        def __init__(self, rules, current_index, parent=None):
            self.rules = list(rules)

        def exec(self):
            return 1

        def get_selected_index(self):
            return self.rules.index("extra.txt")

    monkeypatch.setattr(mwmod, "RuleListDialog", FakeRuleDialog)
    mw.open_text_file(booka)
    app.processEvents()
    assert mw.library_store.get_book_rule(booka) is None
    assert mw.reader_core.get_chapter_count() == 1
    mw.open_rule_selector()
    app.processEvents()
    assert mw.library_store.get_book_rule(booka) == "extra.txt"
    assert mw.settings_store.get()["chapter_rule_file"] == "默认.txt"
    assert mw.reader_core.get_chapter_count() == 3


def test_book_list_applies_rename(monkeypatch, smoke_window):
    mw, app, book = smoke_window
    import src.ui.main_window as mwmod

    mw.open_text_file(book)
    app.processEvents()

    class FakeBookListDialog:
        def __init__(self, rows, parent=None):
            self.removed = []
            self.renamed = [(str(book.resolve()), "新书名")]

        def exec(self):
            return 0

        def get_selected_path(self):
            return None

    monkeypatch.setattr(mwmod, "BookListDialog", FakeBookListDialog)
    mw.open_book_list()
    assert mw.library_store.get_book(book)["title"] == "新书名"
    assert "新书名" in mw._title_bar.title_label.text()


def test_invalid_bound_rule_falls_back_to_filename_rule(smoke_window):
    mw, app, book = smoke_window
    regex_dir = book.parent / "assets" / "regex"
    regex_dir.mkdir(parents=True)
    (regex_dir / "默认.txt").write_text("^第.*?章", encoding="utf-8")
    (regex_dir / "booka.txt").write_text("^A$", encoding="utf-8")
    (regex_dir / "broken.txt").write_text("(", encoding="utf-8")
    booka = book.parent / "booka.txt"
    booka.write_text("A\none\nA\ntwo", encoding="utf-8")
    mw.open_text_file(booka)
    app.processEvents()
    assert mw.library_store.set_book_rule(booka, "broken.txt") is True

    mw.open_text_file(booka)
    app.processEvents()

    assert mw.reader_core.get_chapter_count() == 2


def test_bookmark_list_applies_rename(monkeypatch, smoke_window):
    mw, app, book = smoke_window
    import src.ui.main_window as mwmod

    mw.open_text_file(book)
    app.processEvents()
    bookmark_id = mw.progress_store.add_bookmark(book, "旧名", 0, "第1章", 0.1)

    class FakeBookmarkListDialog:
        def __init__(self, bookmarks, parent=None, **kwargs):
            self.removed = []
            self.renamed = [(str(book.resolve()), bookmark_id, "新名")]

        def exec(self):
            return 0

        def get_selected(self):
            return None

    monkeypatch.setattr(mwmod, "BookmarkListDialog", FakeBookmarkListDialog)
    mw._open_bookmark_list()
    assert mw.progress_store.get_bookmarks(book)[0]["name"] == "新名"


def test_ctrl_y_removed_from_shortcuts_and_help(smoke_window):
    mw, app, book = smoke_window
    from src.ui.dialogs import SettingsDialog

    assert not hasattr(mw, "_shortcut_on_top")
    assert not hasattr(mw, "toggle_always_on_top")
    dlg = SettingsDialog(mw.settings_controller, mw.preset_store, mw)
    help_text = dlg.tabs.widget(1).toPlainText()
    assert "Ctrl+Y" not in help_text


def test_auto_scroll_guard_toggle_and_persist(smoke_window):
    mw, app, book = smoke_window
    mw.open_text_file(book)
    app.processEvents()
    bar = mw.reader_view.widget.verticalScrollBar()

    # S must not start scrolling while an editable widget has focus
    edit = QLineEdit(mw)
    edit.show()
    edit.setFocus()
    app.processEvents()
    mw._toggle_auto_scroll()
    assert not mw._scroll_timer.isActive()

    # Without editable focus: starts, and ticks advance the scrollbar
    edit.clearFocus()
    mw.setFocus()
    app.processEvents()
    mw._toggle_auto_scroll()
    assert mw._scroll_timer.isActive()
    v0 = bar.value()
    for _ in range(10):
        mw._auto_scroll_tick()
        app.processEvents()
    assert bar.value() > v0

    # +/- persists via the controller immediately (debounced disk write lags)
    mw._adjust_auto_scroll_speed(+10)
    assert mw._auto_scroller.speed == 50.0
    assert mw.settings_controller.get_settings()["auto_scroll_speed"] == 50
    mw._stop_auto_scroll()


def test_auto_scroll_chapter_end_advance_and_final_stop(smoke_window):
    mw, app, book = smoke_window
    mw.open_text_file(book)
    app.processEvents()
    bar = mw.reader_view.widget.verticalScrollBar()

    # Mid-book chapter end: rolls into the next chapter and keeps scrolling
    mw._toggle_auto_scroll()
    mw.reader_core.set_chapter_index(0)
    mw._reload_chapter_view()
    app.processEvents()
    bar.setValue(bar.maximum())
    mw._auto_scroll_tick()
    app.processEvents()
    assert mw.reader_core.get_current_chapter_index() == 1
    assert mw._scroll_timer.isActive()

    # Last chapter end: stops
    last = mw.reader_core.get_chapter_count() - 1
    mw.reader_core.set_chapter_index(last)
    mw._reload_chapter_view()
    app.processEvents()
    bar.setValue(bar.maximum())
    mw._auto_scroll_tick()
    app.processEvents()
    assert not mw._scroll_timer.isActive()
    mw._stop_auto_scroll()


def test_stats_tick_flush_and_close_flush(smoke_window):
    mw, app, book = smoke_window
    mw.open_text_file(book)
    app.processEvents()

    assert mw._stats_active(), "visible+mouse-inside window must count as reading"
    for _ in range(31):
        mw._stats_tick()

    data = json.loads((book.parent / "stats.json").read_text(encoding="utf-8"))
    assert sum(data["days"].values()) == 30.0  # batched at >= 30 s
    assert mw._stats_buffer_seconds == 1.0

    mw.close()
    app.processEvents()
    data = json.loads((book.parent / "stats.json").read_text(encoding="utf-8"))
    assert sum(data["days"].values()) == 31.0  # closeEvent flushed the rest
    book_entry = next(iter(data["books"].values()))
    assert book_entry["seconds"] == 31.0


def test_stats_inactive_when_hidden_or_minimized(smoke_window):
    mw, app, book = smoke_window
    mw.open_text_file(book)
    app.processEvents()
    assert mw._stats_active()
    mw.hide()
    app.processEvents()
    assert not mw._stats_active(), "hidden window must not accumulate time"
    mw.show()
    app.processEvents()
    assert mw._stats_active()


def test_settings_dialog_constructs_and_renders_preview(smoke_window):
    """Regression: _update_preview used a stale `from .style import ...`
    relative import after the gui.py -> src.ui split, crashing on open."""
    mw, app, book = smoke_window
    from src.ui.dialogs import SettingsDialog

    dlg = SettingsDialog(mw.settings_controller, mw.preset_store, mw)
    rendered = dlg.preview.toPlainText()
    assert "Sample text" in rendered


def test_no_tray_icon_and_update_service_wired(smoke_window):
    """User decision (v0.4.2): the app ships WITHOUT a tray icon — the
    settings dialog is the sole update surface. The update service stays
    wired and its state machine keeps running headless."""
    mw, app, book = smoke_window
    assert not hasattr(mw, "tray"), "tray icon removed by user decision"
    assert not hasattr(mw, "_update_action")
    svc = mw.update_service
    assert svc is not None and svc.is_frozen is False  # dev build: inert
    svc._set_state("available", "发现新版本 v0.4.2（点击更新）")
    app.processEvents()
    assert svc.state == "available"  # state machine works without the tray


def test_settings_dialog_update_group_roundtrip(smoke_window):
    """The 更新 group drives the service: mode persists, check button runs."""
    mw, app, book = smoke_window
    from src.ui.dialogs import SettingsDialog
    from src.updater import UpdateCheckResult

    dlg = SettingsDialog(
        mw.settings_controller,
        mw.preset_store,
        mw,
        update_service=mw.update_service,
    )
    assert dlg.mode_combo.currentData() == "notify"

    dlg.mode_combo.setCurrentIndex(0)  # 关闭更新
    assert mw.settings_store.get()["update_mode"] == "off"

    dlg.mode_combo.setCurrentIndex(2)  # 静默自动
    assert mw.settings_store.get()["update_mode"] == "auto"

    # 立即检查 → service.manual_check()（注入桩函数，不打真网络）
    calls = []

    def fake_check():
        calls.append(1)
        return UpdateCheckResult(release=None, is_update=False, error="测试桩")

    mw.update_service.check_fn = fake_check
    dlg.check_now_btn.click()
    assert pump_until(lambda: len(calls) >= 1), "check button must run a check"
    app.processEvents()
    assert dlg.update_result_label.text()  # result row rendered something


def test_settings_dialog_update_now_button_triggers_swap(smoke_window):
    """The 更新 group must offer a real click target: 立即更新 enabled only
    while a release is available (the result label is plain text — the
    v0.4.1 report was '点不了' because users clicked the label)."""
    mw, app, book = smoke_window
    from src.ui.dialogs import SettingsDialog
    from src.updater import ReleaseInfo, UpdateAsset, UpdateCheckResult

    apply_calls = []

    def fake_apply(release):
        apply_calls.append(release)
        return (True, None)

    mw.update_service.apply_fn = fake_apply

    dlg = SettingsDialog(
        mw.settings_controller,
        mw.preset_store,
        mw,
        update_service=mw.update_service,
    )
    assert dlg.update_now_btn.isEnabled() is False  # idle: nothing to install

    release = ReleaseInfo(
        tag_name="v0.4.1",
        windows_zip=UpdateAsset(
            name="Assassin-v0.4.1-windows.zip",
            url="https://example.invalid/win.zip",
            size=55_000_000,
        ),
        checksums_url=None,
    )
    mw.update_service.check_fn = lambda: UpdateCheckResult(
        release=release, is_update=True, error=None
    )
    mw.update_service.manual_check()
    assert pump_until(lambda: mw.update_service.state == "available")
    app.processEvents()
    assert dlg.update_now_btn.isEnabled() is True

    dlg.update_now_btn.click()
    assert pump_until(lambda: len(apply_calls) == 1), "button must run the swap"
    assert apply_calls[0].tag_name == "v0.4.1"


def pump_until(cond, timeout_s=3.0):
    import time
    from PySide6.QtCore import QCoreApplication

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_startup_self_heal_restores_missing_exe(monkeypatch, tmp_path):
    """A crashed swap (exe gone, .bak present) is healed before the UI shows."""
    book = tmp_path / "healbook.txt"
    book.write_text(BOOK_CONTENT, encoding="utf-8")
    (tmp_path / "Assassin.exe.bak").write_bytes(b"OLD-EXE")

    for module, names in [
        ("src.ui.main_window", ["get_app_dir", "get_data_dir"]),
        ("src.progress", ["get_app_dir"]),
        ("src.presets", ["get_app_dir"]),
        ("src.library", ["get_app_dir"]),
        ("src.stats", ["get_app_dir"]),
    ]:
        import importlib

        mod = importlib.import_module(module)
        for name in names:
            monkeypatch.setattr(mod, name, lambda: tmp_path)

    from src.gui import MainWindow

    _app = QApplication.instance() or QApplication([])
    mw = MainWindow()
    mw._stats_buffer_seconds = 0.0
    mw._scroll_timer.stop()
    mw._stats_timer.stop()

    assert (tmp_path / "Assassin.exe").read_bytes() == b"OLD-EXE"
    assert not (tmp_path / "Assassin.exe.bak").exists()


def test_save_reading_state_uses_normal_geometry_when_maximized(smoke_window):
    """Minimized/maximized windows must persist their normal geometry."""
    mw, app, book = smoke_window
    mw.open_text_file(book)
    app.processEvents()
    mw.setGeometry(123, 45, 640, 480)
    app.processEvents()
    mw.showMaximized()
    app.processEvents()
    assert mw.geometry().getRect() != (123, 45, 640, 480)

    mw._save_reading_state()
    assert mw.reading_state.get_state()["window_geometry"] == {
        "x": 123,
        "y": 45,
        "width": 640,
        "height": 480,
    }


def test_window_move_persists_geometry_before_close(smoke_window):
    """Geometry is saved after a move without waiting for closeEvent."""
    mw, app, book = smoke_window
    mw.move(222, 111)
    app.processEvents()
    assert pump_until(
        lambda: (
            mw.reading_state.path.exists()
            and json.loads(
                mw.reading_state.path.read_text(encoding="utf-8")
            )
            .get("window_geometry", {})
            .get("x")
            == 222
        ),
        timeout_s=2.0,
    )


# ---- 回车翻页键（v0.4.3）：向下翻 80%，只向下；章末停在原地 ----


def test_return_shortcut_pages_down_80_percent(smoke_window):
    """主回车向下翻 80% 视口：步进、累积与快捷键接线。"""
    mw, app, book = smoke_window
    mw.open_text_file(book)
    app.processEvents()

    assert mw._shortcut_page_down.key() == QKeySequence(Qt.Key_Return)
    bar = mw.reader_view.widget.verticalScrollBar()
    assert bar.maximum() > 0, "fixture 书必须可滚动，否则步进断言无意义"

    step = round(bar.pageStep() * 0.8)
    mw._on_return_key()
    app.processEvents()
    assert bar.value() == step

    mw._on_return_key()
    app.processEvents()
    assert bar.value() == min(bar.maximum(), 2 * step)


def test_enter_pages_down_clamps_at_bottom_without_chapter_turn(smoke_window):
    """章末（滚动条到底）再按回车：停在原地，不滚章（用户决策）。"""
    mw, app, book = smoke_window
    mw.open_text_file(book)
    app.processEvents()
    bar = mw.reader_view.widget.verticalScrollBar()
    bar.setValue(bar.maximum())
    app.processEvents()

    mw._on_return_key()
    app.processEvents()
    assert bar.value() == bar.maximum()
    assert mw.reader_core.get_current_chapter_index() == 0


def test_enter_in_search_edit_keeps_search_semantics(smoke_window):
    """搜索输入框聚焦时回车仍是"搜索/下一条"，不走翻页分支。"""
    mw, app, book = smoke_window
    mw.open_text_file(book)
    app.processEvents()

    mw._open_search()
    app.processEvents()
    assert QApplication.focusWidget() is mw.search_bar._query_edit

    page_calls = []
    mw._page_down = lambda: page_calls.append(1)  # 翻页分支侦探

    mw.search_bar._query_edit.setText("滚动正文行")
    mw._on_return_key()
    app.processEvents()

    assert mw._search_query == "滚动正文行"  # 搜索路径跑了
    assert mw.search_bar._count_label.text().startswith("1/")
    assert page_calls == []  # 没有翻页
    mw._close_search()


def test_enter_without_book_is_noop(smoke_window):
    """无书打开（欢迎页，无可滚动内容）：回车 no-op 不崩。"""
    mw, app, _book = smoke_window
    assert mw.reader_view.widget.verticalScrollBar().maximum() == 0
    mw._on_return_key()
    app.processEvents()
    assert mw.reader_view.widget.verticalScrollBar().value() == 0


def test_shortcuts_help_page_lists_enter_paging(smoke_window):
    """设置对话框快捷键帮助页列出回车翻页语义。"""
    mw, app, book = smoke_window
    from src.ui.dialogs import SettingsDialog

    dlg = SettingsDialog(mw.settings_controller, mw.preset_store, mw)
    help_text = dlg.tabs.widget(1).toPlainText()
    assert "向下翻页 80%" in help_text
    assert "搜索：下一条" in help_text  # 搜索框内回车语义保留


# ---- 更新下载进度条（v0.4.4：仅设置页内）----


def test_update_progress_bar_shows_during_download_and_hides(smoke_window):
    mw, app, book = smoke_window
    from src.ui.dialogs import SettingsDialog

    svc = mw.update_service
    dlg = SettingsDialog(
        mw.settings_controller, mw.preset_store, mw, update_service=svc
    )
    dlg.show()
    app.processEvents()
    bar = dlg.update_progress_bar
    assert not bar.isVisible(), "idle: no progress bar"

    svc._set_state("downloading", "正在下载更新…")
    app.processEvents()
    assert bar.isVisible(), "downloading: bar appears (busy before first progress)"

    svc.download_progress.emit(25_000_000, 55_000_000)
    app.processEvents()
    assert bar.value() == round(25_000_000 * 100 / 55_000_000)

    svc._set_state("ready", "已就绪 v0.4.4，下次启动生效")
    app.processEvents()
    assert not bar.isVisible()
    dlg.close()


def test_update_group_replays_service_state_on_open(smoke_window):
    """重开设置页必须回放服务当前状态与进度（修"关页后看不到进度"缺口）。"""
    mw, app, book = smoke_window
    from src.ui.dialogs import SettingsDialog

    svc = mw.update_service
    svc._set_state("downloading", "正在下载更新…")
    svc.last_progress = (11_000_000, 55_000_000)

    dlg = SettingsDialog(
        mw.settings_controller, mw.preset_store, mw, update_service=svc
    )
    dlg.show()
    app.processEvents()
    assert dlg.update_result_label.text() == "正在下载更新…"
    assert dlg.update_progress_bar.isVisible()
    assert dlg.update_progress_bar.value() == round(11_000_000 * 100 / 55_000_000)
    dlg.close()


# ---- 阅读位置恢复（v0.4.6）----


def _stop_window_timers(mw):
    mw._stats_buffer_seconds = 0.0
    for name in (
        "_scroll_timer",
        "_stats_timer",
        "_geometry_save_timer",
        "_reading_save_timer",
        "_scroll_restore_timer",
        "_auto_save_timer",
        "_mouse_check_timer",
        "_auto_hide_timer",
    ):
        timer = getattr(mw, name, None)
        if timer is not None:
            timer.stop()


def test_restore_roundtrip_across_restarts(smoke_window):
    """读到 13 章关闭，下次打开仍回到 13 章与章内位置（回归：会话落后）。"""
    mw0, app, book = smoke_window
    _stop_window_timers(mw0)
    from src.gui import MainWindow

    mw1 = MainWindow()
    mw1.show()
    app.processEvents()
    try:
        mw1.open_text_file(book)
        app.processEvents()
        mw1.reader_core.set_chapter_index(1)
        mw1._reload_chapter_view()
        app.processEvents()
        bar = mw1.reader_view.widget.verticalScrollBar()
        assert bar.maximum() > 0
        target = round(bar.maximum() * 0.4)
        bar.setValue(target)
        app.processEvents()
    finally:
        _stop_window_timers(mw1)
        mw1.close()
        app.processEvents()

    mw2 = MainWindow()
    mw2.show()
    try:
        app.processEvents()
        assert pump_until(
            lambda: mw2.reader_core.current_index == 1
            and abs(mw2.reader_view.widget.verticalScrollBar().value() - target) <= 2,
            timeout_s=2.0,
        ), (
            "first restore failed: chapter",
            mw2.reader_core.current_index,
            "scroll",
            mw2.reader_view.widget.verticalScrollBar().value(),
        )
        mw2.go_next_chapter()
        app.processEvents()
        bar2 = mw2.reader_view.widget.verticalScrollBar()
        target2 = round(bar2.maximum() * 0.6)
        bar2.setValue(target2)
        app.processEvents()
    finally:
        _stop_window_timers(mw2)
        mw2.close()
        app.processEvents()

    mw3 = MainWindow()
    mw3.show()
    try:
        app.processEvents()
        assert pump_until(
            lambda: mw3.reader_core.current_index == 2
            and abs(mw3.reader_view.widget.verticalScrollBar().value() - target2) <= 2,
            timeout_s=2.0,
        ), (
            "second restore failed: chapter",
            mw3.reader_core.current_index,
            "scroll",
            mw3.reader_view.widget.verticalScrollBar().value(),
        )
    finally:
        _stop_window_timers(mw3)
        mw3.close()
        app.processEvents()


def test_restore_prefers_fresh_progress_over_legacy_reading_state(smoke_window):
    """旧版 reading_state.json（无时间戳）过期时，进度以 progress.json 为准。"""
    mw0, app, book = smoke_window
    _stop_window_timers(mw0)
    from src.gui import MainWindow
    from src.progress import ProgressStore

    ProgressStore().save_progress(book, 2, 0.5)
    (book.parent / "reading_state.json").write_text(
        json.dumps(
            {
                "last_file": str(book.resolve()),
                "chapter_index": 1,
                "scroll_position": 1234,
                "window_geometry": {
                    "x": 10,
                    "y": 10,
                    "width": 800,
                    "height": 500,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    mw = MainWindow()
    mw.show()
    try:
        app.processEvents()
        bar = mw.reader_view.widget.verticalScrollBar()
        assert pump_until(
            lambda: mw.reader_core.current_index == 2
            and abs(bar.value() - round(0.5 * bar.maximum())) <= 2,
            timeout_s=2.0,
        ), (
            "stale reading_state overrode fresh progress: chapter",
            mw.reader_core.current_index,
            "scroll",
            bar.value(),
            "max",
            bar.maximum(),
        )
    finally:
        _stop_window_timers(mw)
        mw.close()
        app.processEvents()


def test_scroll_position_is_saved_while_reading(smoke_window):
    """滚动后防抖落盘：即使异常退出也不会丢掉整个会话的位置。"""
    mw, app, book = smoke_window
    mw.open_text_file(book)
    app.processEvents()
    bar = mw.reader_view.widget.verticalScrollBar()
    target_ratio = 0.25
    bar.setValue(round(bar.maximum() * target_ratio))
    app.processEvents()
    state_path = book.parent / "reading_state.json"

    def saved():
        if not state_path.exists():
            return False
        data = json.loads(state_path.read_text(encoding="utf-8"))
        ratio = data.get("scroll_ratio")
        return ratio is not None and abs(ratio - target_ratio) < 0.02

    assert pump_until(saved, timeout_s=2.5), state_path.read_text(encoding="utf-8")


def test_settings_restart_button_enabled_only_when_ready(smoke_window):
    """换装就绪后设置页提供“立即重启生效”，其余状态禁用。"""
    mw, app, book = smoke_window
    from src.ui.dialogs import SettingsDialog

    svc = mw.update_service
    svc.is_frozen = True
    try:
        svc.restart_requested.disconnect(mw._restart_for_update)
    except (RuntimeError, TypeError):
        pass
    dlg = SettingsDialog(
        mw.settings_controller, mw.preset_store, mw, update_service=svc
    )
    dlg.show()
    app.processEvents()
    assert not dlg.restart_now_btn.isEnabled(), "only ready enables restart"

    svc._set_state("ready", "已就绪 v0.4.6，下次启动生效")
    app.processEvents()
    assert dlg.restart_now_btn.isEnabled()

    seen = []
    svc.restart_requested.connect(lambda: seen.append(1))
    dlg.restart_now_btn.click()
    app.processEvents()
    assert seen == [1], "clicking restart must ask the service to relaunch"
    dlg.close()


# ---- single-instance activation and update-restart handoff ----


def test_secondary_launch_activates_hidden_window(smoke_window):
    mw, app, book = smoke_window
    mw.hide()
    app.processEvents()
    assert not mw.isVisible()

    mw.activate_from_secondary()
    app.processEvents()
    assert mw.isVisible()


def test_update_restart_releases_instance_lock_before_spawn(
    smoke_window, monkeypatch
):
    import src.ui.main_window as mw_mod

    mw, app, book = smoke_window
    events = []
    state_saves = []

    class FakeGuard:
        def release(self):
            events.append("release")

        def try_acquire(self):
            events.append("reacquire")
            return True

    class FakeQProcess:
        @staticmethod
        def startDetached(*args, **kwargs):
            events.append("spawn")
            return (True, 0)

    class FakeApp:
        def quit(self):
            events.append("quit")

    class FakeQApplication:
        @staticmethod
        def instance():
            return FakeApp()

    mw._single_instance = FakeGuard()
    monkeypatch.setattr(
        mw.reading_state,
        "save_state",
        lambda *args, **kwargs: state_saves.append(1),
    )
    monkeypatch.setattr(
        mw.progress_store,
        "save_progress",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(mw_mod, "QProcess", FakeQProcess)
    monkeypatch.setattr(mw_mod, "QApplication", FakeQApplication)

    try:
        mw._restart_for_update()
        assert events == ["release", "spawn", "quit"]
        assert mw._restarting_for_update is True
        # The old process already saved once; its quit-time save must be skipped
        # so it cannot overwrite the freshly started instance's state.
        assert len(state_saves) == 1
        mw._save_reading_state()
        assert len(state_saves) == 1
    finally:
        mw._restarting_for_update = False


def test_update_restart_spawn_failure_reclaims_instance(smoke_window, monkeypatch):
    import src.ui.main_window as mw_mod

    mw, app, book = smoke_window
    events = []

    class FakeGuard:
        def release(self):
            events.append("release")

        def try_acquire(self):
            events.append("reacquire")
            return True

    class FakeQProcess:
        @staticmethod
        def startDetached(*args, **kwargs):
            events.append("spawn")
            return (False, 0)

    mw._single_instance = FakeGuard()
    monkeypatch.setattr(mw.reading_state, "save_state", lambda *a, **k: None)
    monkeypatch.setattr(
        mw.progress_store, "save_progress", lambda *a, **k: None
    )
    monkeypatch.setattr(mw_mod, "QProcess", FakeQProcess)

    mw._restart_for_update()
    assert events == ["release", "spawn", "reacquire"]
    assert mw._restarting_for_update is False


def test_settings_wheel_lines_applies_to_reader(smoke_window):
    mw, app, book = smoke_window
    from src.ui.dialogs import SettingsDialog

    dlg = SettingsDialog(mw.settings_controller, mw.preset_store, mw)
    try:
        dlg.wheel_lines_spin.setValue(5)
        dlg.accept()
        app.processEvents()
    finally:
        dlg.close()

    assert mw.settings_controller.get_settings()["wheel_scroll_lines"] == 5
    assert mw.reader_view.widget.wheel_scroll_lines == 5
