"""Application chrome theme: QSS built from a light/dark mode flag.

The reading area keeps its own HTML/CSS (settings-driven); this module styles
the *chrome* around it — title bar, search bar, dialogs — so the window
looks designed instead of default-Qt. Zero new dependencies.

The mode is derived from the user's background color (``is_dark_color``):
a dark reading background gets a dark title bar and dark dialogs.
"""

from typing import Optional

ACCENT_LIGHT = "#4a89dc"
ACCENT_DARK = "#5d9cec"

# Weighted sRGB luminance threshold: below = dark surface.
_DARK_LUMINANCE_THRESHOLD = 0.45


def _parse_hex(color: Optional[str]) -> Optional[tuple]:
    """Parse '#RGB' / '#RRGGBB' into an (r, g, b) 0-255 tuple, else None."""
    if not isinstance(color, str):
        return None
    value = color.strip()
    if value.startswith("#"):
        value = value[1:]
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    if len(value) != 6:
        return None
    try:
        return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))
    except ValueError:
        return None


def is_dark_color(color: Optional[str]) -> bool:
    """True when the hex color is dark enough to want a dark chrome.

    Unknown/unparseable values fall back to False (light chrome — the
    historical default), never raise.
    """
    rgb = _parse_hex(color)
    if rgb is None:
        return False
    r, g, b = (channel / 255.0 for channel in rgb)
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return luminance < _DARK_LUMINANCE_THRESHOLD


def build_app_qss(is_dark: bool) -> str:
    """Build the application-wide stylesheet for the requested mode."""
    if is_dark:
        text = "#e8e8e8"
        muted = "#9a9a9a"
        hover = "#3c3c44"
        pressed = "#48484f"
        border = "#3a3a3a"
        input_bg = "#2a2a2a"
        dialog_bg = "#252525"
        scroll_handle = "#4a4a52"
        accent = ACCENT_DARK
    else:
        text = "#333333"
        muted = "#888888"
        hover = "#ececec"
        pressed = "#dedede"
        border = "#d0d0d0"
        input_bg = "#ffffff"
        dialog_bg = "#f7f7f7"
        scroll_handle = "#c4c4c4"
        accent = ACCENT_LIGHT

    return f"""
/* ---- chrome containers ---- */
QDialog, QGroupBox {{
    background-color: {dialog_bg};
}}
#titleBar {{
    background: transparent;
}}
#titleBar QLabel {{
    color: {text};
    font-size: 12px;
    background: transparent;
}}
#titleBar QLabel#titleStatus {{
    color: {muted};
    font-weight: normal;
}}

/* ---- title bar buttons: flat, round hover chip ---- */
#titleBar QPushButton {{
    color: {text};
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 2px;
    font-size: 13px;
}}
#titleBar QPushButton:hover {{
    background: {hover};
}}
#titleBar QPushButton:pressed {{
    background: {pressed};
}}

/* ---- search bar ---- */
#searchBar {{
    background: transparent;
    border-top: 1px solid {border};
}}
#searchBar QLineEdit {{
    background: {input_bg};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 3px 8px;
}}
#searchBar QLineEdit:focus {{
    border: 1px solid {accent};
}}
#searchBar QLabel {{
    color: {muted};
    background: transparent;
}}
#searchBar QPushButton {{
    color: {text};
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 14px;
}}
#searchBar QPushButton:hover {{
    background: {hover};
}}
#searchBar QPushButton:pressed {{
    background: {pressed};
}}

/* ---- inputs ---- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background-color: {input_bg};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 3px 8px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 1px solid {accent};
}}
QComboBox::drop-down {{
    border: none;
    width: 20px;
}}
QComboBox QAbstractItemView {{
    background-color: {input_bg};
    color: {text};
    border: 1px solid {border};
    selection-background-color: {accent};
}}

/* ---- buttons inside dialogs: flat with border ---- */
QDialog QPushButton {{
    background-color: {input_bg};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 5px 14px;
}}
QDialog QPushButton:hover {{
    border: 1px solid {accent};
    color: {accent};
}}
QDialog QPushButton:pressed {{
    background-color: {hover};
}}
QDialog QPushButton:default {{
    background-color: {accent};
    color: #ffffff;
    border: 1px solid {accent};
}}
QDialog QPushButton:default:hover {{
    color: #ffffff;
    border: 1px solid {accent};
}}

/* ---- lists, tabs, groups ---- */
QDialog QTextBrowser {{
    background-color: {input_bg};
    color: {text};
    border: none;
}}
QListWidget {{
    background-color: {input_bg};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
}}
QListWidget::item {{
    padding: 4px 6px;
}}
QListWidget::item:selected {{
    background-color: {accent};
    color: #ffffff;
}}
QGroupBox {{
    border: 1px solid {border};
    border-radius: 6px;
    margin-top: 10px;
    color: {text};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 8px;
    padding: 0 4px;
    color: {muted};
}}
QTabWidget::pane {{
    border: 1px solid {border};
    border-radius: 4px;
}}
QTabBar::tab {{
    color: {text};
    background: transparent;
    padding: 5px 14px;
    border: none;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{
    color: {accent};
    border-bottom: 2px solid {accent};
}}
QTabBar::tab:hover {{
    color: {accent};
}}

/* ---- slim scrollbars (dialogs; the reader hides its own) ---- */
QScrollBar:vertical {{
    background: transparent;
    width: 8px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {scroll_handle};
    border-radius: 4px;
    min-height: 24px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}

/* ---- tooltips ---- */
QToolTip {{
    background-color: {input_bg};
    color: {text};
    border: 1px solid {border};
    padding: 3px;
}}
""".strip()
