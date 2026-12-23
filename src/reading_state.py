from pathlib import Path
import json
import time
from typing import Any, Dict, Optional

from .app_paths import get_app_dir


def pick_restore_position(
    reading_state: Dict[str, Any], progress: Dict[str, Any]
) -> Dict[str, Any]:
    """Choose the authoritative reading position for the last book.

    ``reading_state.json`` (chapter + scroll snapshot) and the per-book record
    in ``progress.json`` (chapter_index + scroll_ratio) are written together,
    but either write can be lost (locked file, crash, sync tool). The record
    with the newer timestamp wins; legacy payloads without timestamps prefer
    the per-book record (the documented source of truth) and fall back to
    reading_state when progress has no entry.

    Returns ``{"chapter_index": int, "scroll_ratio": Optional[float],
    "scroll_position": int}``; scroll_ratio is None when the chosen source
    only carries a pixel position (legacy reading_state).
    """
    pg_has = progress.get("chapter_index") is not None
    try:
        rs_ts = float(reading_state.get("saved_at") or 0.0)
    except (TypeError, ValueError):
        rs_ts = 0.0
    try:
        pg_ts = float(progress.get("updated_at") or 0.0)
    except (TypeError, ValueError):
        pg_ts = 0.0
    if rs_ts > 0.0 or pg_ts > 0.0:
        prefer_reading_state = rs_ts > pg_ts
    else:
        prefer_reading_state = not pg_has

    if prefer_reading_state:
        chapter = reading_state.get("chapter_index", 0)
        ratio = reading_state.get("scroll_ratio")
        px = reading_state.get("scroll_position", 0)
    else:
        chapter = progress.get("chapter_index", 0)
        ratio = progress.get("scroll_ratio")
        px = 0
    try:
        chapter_idx = int(chapter or 0)
    except (TypeError, ValueError):
        chapter_idx = 0
    try:
        ratio_val = float(ratio) if ratio is not None else None
    except (TypeError, ValueError):
        ratio_val = None
    if ratio_val is not None:
        ratio_val = max(0.0, min(1.0, ratio_val))
    try:
        px_val = max(0, int(px or 0))
    except (TypeError, ValueError):
        px_val = 0
    return {
        "chapter_index": chapter_idx,
        "scroll_ratio": ratio_val,
        "scroll_position": px_val,
    }


class ReadingState:
    """Stores and retrieves last reading state (file path, scroll position, chapter index)."""

    def __init__(self, path: Optional[Path] = None):
        app_dir = get_app_dir()
        self.path = path or (app_dir / "reading_state.json")
        self._data: Dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            try:
                with self.path.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self._data = data
            except Exception:
                self._data = {}

    def _atomic_write(self) -> None:
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)
        tmp.replace(self.path)

    def save_state(
        self,
        file_path: Optional[Path],
        chapter_index: int = 0,
        scroll_position: int = 0,
        window_geometry: Optional[Dict[str, int]] = None,
        scroll_ratio: Optional[float] = None,
    ) -> None:
        """Save current reading state."""
        self._data["last_file"] = str(file_path.resolve()) if file_path else None
        self._data["chapter_index"] = chapter_index
        self._data["scroll_position"] = scroll_position
        if scroll_ratio is None:
            self._data.pop("scroll_ratio", None)
        else:
            self._data["scroll_ratio"] = max(0.0, min(1.0, float(scroll_ratio)))
        if window_geometry:
            self._data["window_geometry"] = window_geometry
        self._data["saved_at"] = time.time()
        try:
            self._atomic_write()
        except Exception:
            pass

    def reset_position(self, file_path: Optional[Path]) -> None:
        self.save_state(
            file_path=file_path,
            chapter_index=0,
            scroll_position=0,
            scroll_ratio=0.0,
        )

    def get_state(self) -> Dict[str, Any]:
        """Get last reading state."""
        return {
            "last_file": self._data.get("last_file"),
            "chapter_index": self._data.get("chapter_index", 0),
            "scroll_position": self._data.get("scroll_position", 0),
            "scroll_ratio": self._data.get("scroll_ratio"),
            "saved_at": self._data.get("saved_at", 0.0),
            "window_geometry": self._data.get("window_geometry"),
        }

    def get_last_file(self) -> Optional[Path]:
        """Get path to last opened file, or None if not set or file doesn't exist."""
        last = self._data.get("last_file")
        if last:
            p = Path(last)
            if p.exists():
                return p
        return None
