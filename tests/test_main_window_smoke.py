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


def test_always_on_top_toggle_preserves_geometry_and_persists(smoke_window):
    mw, app, book = smoke_window
    geo0 = (
        mw.geometry().x(),
        mw.geometry().y(),
        mw.geometry().width(),
        mw.geometry().height(),
    )

    mw.toggle_always_on_top()
    app.processEvents()
    assert bool(mw.windowFlags() & Qt.WindowStaysOnTopHint)
    geo1 = (
        mw.geometry().x(),
        mw.geometry().y(),
        mw.geometry().width(),
        mw.geometry().height(),
    )
    assert geo1 == geo0
    assert mw.settings_controller.get_settings()["window_on_top"] is True

    mw.toggle_always_on_top()
    app.processEvents()
    assert not bool(mw.windowFlags() & Qt.WindowStaysOnTopHint)
    assert mw.settings_controller.get_settings()["window_on_top"] is False
    geo2 = (
        mw.geometry().x(),
        mw.geometry().y(),
        mw.geometry().width(),
        mw.geometry().height(),
    )
    assert geo2 == geo0


def test_settings_dialog_constructs_and_renders_preview(smoke_window):
    """Regression: _update_preview used a stale `from .style import ...`
    relative import after the gui.py -> src.ui split, crashing on open."""
    mw, app, book = smoke_window
    from src.ui.dialogs import SettingsDialog

    dlg = SettingsDialog(mw.settings_controller, mw.preset_store, mw)
    rendered = dlg.preview.toPlainText()
    assert "Sample text" in rendered


def test_always_on_top_startup_restore(monkeypatch, tmp_path):
    book = tmp_path / "smokebook.txt"
    book.write_text(BOOK_CONTENT, encoding="utf-8")

    for module in ["src.ui.main_window", "src.progress", "src.presets",
                   "src.library", "src.stats"]:
        import importlib

        mod = importlib.import_module(module)
        monkeypatch.setattr(mod, "get_app_dir", lambda: tmp_path)
    import importlib

    monkeypatch.setattr(
        importlib.import_module("src.ui.main_window"), "get_data_dir",
        lambda: tmp_path,
    )

    from src.settings_store import SettingsStore
    from src.gui import MainWindow

    # Keep a module-level reference alive: a discarded QApplication can be
    # garbage-collected and take the window down with it.
    _app = QApplication.instance() or QApplication([])
    SettingsStore(tmp_path / "settings.json").save({"window_on_top": True}, debounce_ms=0)
    mw = MainWindow()
    assert bool(mw.windowFlags() & Qt.WindowStaysOnTopHint)
