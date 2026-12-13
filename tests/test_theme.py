"""Tests for the app theme (pure logic: luminance derivation + QSS build)."""

import pytest

from src.ui.theme import build_app_qss, is_dark_color


@pytest.mark.parametrize(
    "color,expected",
    [
        ("#FFFFFF", False),
        ("#ffffff", False),
        ("#000000", True),
        ("#111111", True),
        ("#2d2d2d", True),
        ("#7f7f7f", False),  # mid gray is light-side
        ("#808080", False),
        ("#1e1e2e", True),
        ("#FFF", False),
        ("#000", True),
    ],
)
def test_is_dark_color(color, expected):
    assert is_dark_color(color) is expected


@pytest.mark.parametrize("bad", ["", "white", "#GGGGGG", "#12345", None])
def test_is_dark_color_invalid_inputs_are_light(bad):
    """Unknown values fall back to the light chrome (the historical default)."""
    assert is_dark_color(bad) is False


def test_build_app_qss_differs_between_modes():
    light = build_app_qss(is_dark=False)
    dark = build_app_qss(is_dark=True)
    assert light != dark


def test_build_app_qss_targets_key_widgets():
    qss = build_app_qss(is_dark=False)
    for selector in ("#titleBar", "#searchBar", "QDialog", "QLineEdit", "QComboBox"):
        assert selector in qss
    # Title bar and search bar buttons are styled through their containers
    assert "#titleBar QPushButton" in qss
    assert "#searchBar QPushButton" in qss


def test_build_app_qss_dark_mode_uses_light_text():
    dark = build_app_qss(is_dark=True)
    light = build_app_qss(is_dark=False)
    # dark chrome text is near-white, light chrome text is near-black
    assert "#e8" in dark.lower() or "#f0" in dark.lower() or "#dd" in dark.lower()
    assert "#333" in light or "#2b" in light or "#222" in light


def test_build_app_qss_is_stable_and_complete():
    """No dangling braces (QSS parse failures fail silently at runtime)."""
    for mode in (False, True):
        qss = build_app_qss(is_dark=mode)
        assert qss.count("{") == qss.count("}")
        assert len(qss) > 200
