from pathlib import Path
import json
from typing import Any, Dict, List, Optional, Tuple

from .app_paths import get_app_dir
from .style import validate_color


# Style fields of a preset (everything except the geometry fields
# "position"/"size"). Task 6 applies these through SettingsController.
PRESET_STYLE_KEYS: Tuple[str, ...] = (
    "font_family",
    "font_size",
    "text_color",
    "line_height",
    "bg_color",
    "window_opacity",
)

DEFAULT_TEXT_COLOR = "#111111"
DEFAULT_BG_COLOR = "#FFFFFF"
DEFAULT_FONT_FAMILY = "Noto Sans"
DEFAULT_POSITION = [100, 100]
DEFAULT_SIZE = [400, 500]
DEFAULT_FONT_SIZE = 18
DEFAULT_LINE_HEIGHT = 1.3
DEFAULT_WINDOW_OPACITY = 100.0

FONT_SIZE_MIN = 6
FONT_SIZE_MAX = 200
LINE_HEIGHT_MIN = 1.0
LINE_HEIGHT_MAX = 3.0
WINDOW_OPACITY_MIN = 0.1
WINDOW_OPACITY_MAX = 100.0
SIZE_MIN_WIDTH = 200
SIZE_MIN_HEIGHT = 100


def clamp_to_screen(
    x: int, y: int, width: int, height: int, screen: Tuple[int, int, int, int]
) -> Tuple[int, int, int, int]:
    """Clamp a window rect fully inside the available screen area.

    ``screen`` is the available area as ``(left, top, width, height)``.
    Returns ``(x, y, width, height)``; the window size is always preserved —
    when the window is larger than the screen it is snapped to the
    screen's left/top edge. Pure math, no Qt.
    """
    left, top, screen_width, screen_height = screen
    x = max(left, min(x, left + screen_width - width))
    y = max(top, min(y, top + screen_height - height))
    return x, y, width, height


def _coerce_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _coerce_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _coerce_int_pair(value: Any, default: List[int]) -> List[int]:
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        return [
            _coerce_int(value[0], default[0]),
            _coerce_int(value[1], default[1]),
        ]
    return list(default)


def _sanitize_color(value: Any, default: str) -> str:
    if isinstance(value, str) and validate_color(value):
        return value
    return default


def _sanitize_preset(data: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize a preset dict to the fixed 8-field schema at save time.

    Colors are validated with ``style.validate_color`` (invalid → defaults),
    numbers are clamped to their ranges, and ``position``/``size`` are
    forced to int lists. Screen clamping is NOT done here — that is
    ``clamp_to_screen``'s job at apply time.
    """
    data = data if isinstance(data, dict) else {}
    position = _coerce_int_pair(data.get("position"), DEFAULT_POSITION)
    size = _coerce_int_pair(data.get("size"), DEFAULT_SIZE)
    size[0] = max(SIZE_MIN_WIDTH, size[0])
    size[1] = max(SIZE_MIN_HEIGHT, size[1])

    font_size = _coerce_int(data.get("font_size"), DEFAULT_FONT_SIZE)
    font_size = max(FONT_SIZE_MIN, min(FONT_SIZE_MAX, font_size))
    line_height = _coerce_float(data.get("line_height"), DEFAULT_LINE_HEIGHT)
    line_height = max(LINE_HEIGHT_MIN, min(LINE_HEIGHT_MAX, line_height))
    opacity = _coerce_float(data.get("window_opacity"), DEFAULT_WINDOW_OPACITY)
    opacity = max(WINDOW_OPACITY_MIN, min(WINDOW_OPACITY_MAX, opacity))

    font_family = data.get("font_family")
    if not isinstance(font_family, str) or not font_family:
        font_family = DEFAULT_FONT_FAMILY

    return {
        "position": position,
        "size": size,
        "font_family": font_family,
        "font_size": font_size,
        "text_color": _sanitize_color(data.get("text_color"), DEFAULT_TEXT_COLOR),
        "line_height": line_height,
        "bg_color": _sanitize_color(data.get("bg_color"), DEFAULT_BG_COLOR),
        "window_opacity": opacity,
    }


class PresetStore:
    """Named style presets persisted as JSON: ``{"presets": {name: {...}}}``.

    Same storage pattern as LibraryStore: corruption-tolerant load,
    atomic write via tmp file + ``Path.replace``.
    """

    def __init__(self, path: Optional[Path] = None):
        app_dir = get_app_dir()
        self.path = path or (app_dir / "presets.json")
        self._data: Dict[str, Any] = {"presets": {}}
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            try:
                with self.path.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and isinstance(data.get("presets"), dict):
                    self._data = data
            except Exception:
                # keep empty on error (corrupt file tolerated)
                self._data = {"presets": {}}

    def _atomic_write(self, data: Dict[str, Any]) -> None:
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        tmp.replace(self.path)

    def _presets(self) -> Dict[str, Dict[str, Any]]:
        return self._data.setdefault("presets", {})

    def list_presets(self) -> List[str]:
        return list(self._presets().keys())

    def get_preset(self, name: str) -> Optional[Dict[str, Any]]:
        preset = self._presets().get(name)
        if preset is None:
            return None
        # Sanitize at read: a hand-edited presets.json must never leak raw,
        # possibly malformed values to callers at apply time. _sanitize_preset
        # builds a fresh dict/lists, so the stored record stays unmutated and
        # the caller cannot mutate the in-memory store either.
        return _sanitize_preset(preset)

    def save_preset(self, name: str, data: Dict[str, Any]) -> None:
        # saving an existing name overwrites it
        self._presets()[name] = _sanitize_preset(data)
        try:
            self._atomic_write(self._data)
        except Exception:
            pass

    def delete_preset(self, name: str) -> bool:
        presets = self._presets()
        if name in presets:
            del presets[name]
            try:
                self._atomic_write(self._data)
            except Exception:
                pass
            return True
        return False
