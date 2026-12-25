"""Wheel scrolling: fixed line count, pixels derived from current font metrics."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QWheelEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from src.models import DEFAULT_WHEEL_SCROLL_LINES, StyleSettings  # noqa: E402
from src.presets import PresetStore  # noqa: E402
from src.settings_controller import SettingsController  # noqa: E402
from src.settings_store import DEFAULT_SETTINGS, SettingsStore  # noqa: E402
from src.ui.dialogs import SettingsDialog  # noqa: E402
from src.ui.widgets import (  # noqa: E402
    QtReaderView,
    measure_line_height,
    wheel_scroll_pixels,
)


def _app():
    return QApplication.instance() or QApplication([])


def _wheel_event(delta_y=0, delta_x=0, modifiers=Qt.NoModifier):
    return QWheelEvent(
        QPointF(50, 50),
        QPointF(50, 50),
        QPoint(0, 0),
        QPoint(delta_x, delta_y),
        Qt.NoButton,
        modifiers,
        Qt.NoScrollPhase,
        False,
    )


def test_wheel_scroll_pixels_is_fixed_lines_per_notch():
    assert wheel_scroll_pixels(-120, 3, 20.0) == 60
    assert wheel_scroll_pixels(120, 3, 20.0) == -60
    assert wheel_scroll_pixels(-120, 2, 35.5) == 71
    assert wheel_scroll_pixels(-240, 3, 20.0) == 120
    assert wheel_scroll_pixels(0, 3, 20.0) == 0


def test_measure_line_height_scales_with_font_and_line_height():
    _app()
    base = measure_line_height(StyleSettings(font_size=18, line_height=1.0))
    bigger = measure_line_height(StyleSettings(font_size=36, line_height=1.0))
    taller = measure_line_height(StyleSettings(font_size=18, line_height=2.0))
    assert base > 0
    assert bigger > base
    assert taller > base


def test_reader_wheel_scrolls_exact_lines_and_tracks_style_changes():
    app = _app()
    view = QtReaderView()
    style = StyleSettings(
        font_size=18, line_height=1.0, wheel_scroll_lines=3
    )
    view.set_content("<p>" + ("测试行文字 line<br/>" * 200) + "</p>")
    view.apply_style(style)
    view.widget.resize(500, 400)
    view.widget.show()
    app.processEvents()

    bar = view.widget.verticalScrollBar()
    assert bar.maximum() > 500
    bar.setValue(500)
    app.processEvents()

    before = bar.value()
    app.sendEvent(view.widget.viewport(), _wheel_event(-120))
    app.processEvents()
    expected = wheel_scroll_pixels(
        -120, style.wheel_scroll_lines, measure_line_height(style)
    )
    assert bar.value() - before == expected

    # Changing the configured line count must affect the next wheel notch.
    style5 = StyleSettings(
        font_size=18, line_height=1.0, wheel_scroll_lines=5
    )
    view.apply_style(style5)
    app.processEvents()
    bar.setValue(500)
    app.processEvents()
    before = bar.value()
    app.sendEvent(view.widget.viewport(), _wheel_event(-120))
    app.processEvents()
    expected5 = wheel_scroll_pixels(
        -120, style5.wheel_scroll_lines, measure_line_height(style5)
    )
    assert bar.value() - before == expected5
    assert expected5 != expected
    view.widget.close()


def test_wheel_lines_setting_default_and_dialog_roundtrip(tmp_path: Path):
    app = _app()
    assert (
        DEFAULT_SETTINGS["wheel_scroll_lines"]
        == DEFAULT_WHEEL_SCROLL_LINES
        == 3
    )
    store = SettingsStore(tmp_path / "settings.json")
    ctrl = SettingsController(store, debounce_ms=0)
    presets = PresetStore(tmp_path / "presets.json")

    dlg = SettingsDialog(ctrl, presets)
    try:
        assert dlg.wheel_lines_spin.value() == 3
        assert dlg.wheel_lines_spin.minimum() == 1
        assert dlg.wheel_lines_spin.maximum() == 20
        dlg.wheel_lines_spin.setValue(7)
        dlg.accept()
        app.processEvents()
    finally:
        dlg.close()
    assert ctrl.get_settings()["wheel_scroll_lines"] == 7
    assert store.get()["wheel_scroll_lines"] == 7

    dlg2 = SettingsDialog(ctrl, presets)
    try:
        dlg2.wheel_lines_spin.setValue(9)
        dlg2.reject()
    finally:
        dlg2.close()
    assert ctrl.get_settings()["wheel_scroll_lines"] == 7
