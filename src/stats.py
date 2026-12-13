"""Reading-time statistics persistence (stats.json).

Pure logic, no Qt. The GUI accumulates seconds in memory and flushes them
through :meth:`StatsStore.record_seconds` in batches.
"""

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from .app_paths import get_app_dir


class StatsStore:
    """Per-day and per-book reading time, keyed by local date (YYYY-MM-DD).

    Schema::

        {"days": {"2026-12-13": 1234.0},
         "books": {"/books/a.txt": {"seconds": 5678.0,
                                     "last_read": "2026-12-13T22:00:00"}}}

    Same storage pattern as the other stores: corruption-tolerant load,
    atomic write via tmp file + ``Path.replace``.
    """

    def __init__(self, path: Optional[Path] = None):
        app_dir = get_app_dir()
        self.path = path or (app_dir / "stats.json")
        self._data: Dict[str, Any] = {"days": {}, "books": {}}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            with self.path.open("r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return
        if not isinstance(data, dict):
            return
        self._data = {
            "days": data.get("days") if isinstance(data.get("days"), dict) else {},
            "books": data.get("books") if isinstance(data.get("books"), dict) else {},
        }

    def _atomic_write(self) -> None:
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)
        tmp.replace(self.path)

    def record_seconds(
        self,
        book_path: Optional[Path],
        seconds: float,
        today: Optional[str] = None,
        now: Optional[str] = None,
    ) -> None:
        """Accumulate ``seconds`` of reading into today and the current book.

        ``today``/``now`` default to the real local date/time; tests inject
        them. Negative amounts are rejected (a paused session must never
        inflate statistics). A ``None`` book counts towards the day only.
        """
        if seconds < 0:
            raise ValueError("reading time to record must be >= 0")
        if seconds == 0:
            return
        day_key = today or datetime.now().strftime("%Y-%m-%d")
        self._data["days"][day_key] = self._data["days"].get(day_key, 0.0) + float(
            seconds
        )
        if book_path is not None:
            key = str(Path(book_path).resolve())
            book = self._data["books"].setdefault(key, {"seconds": 0.0})
            book["seconds"] = book.get("seconds", 0.0) + float(seconds)
            book["last_read"] = now or datetime.now().isoformat(timespec="seconds")
        try:
            self._atomic_write()
        except Exception:
            pass

    def summary(self, today: Optional[str] = None) -> Dict[str, Any]:
        """Aggregate today / trailing-7-day / total seconds plus a book ranking."""
        today_key = today or datetime.now().strftime("%Y-%m-%d")
        today_dt = datetime.strptime(today_key, "%Y-%m-%d")
        week_start = (today_dt - timedelta(days=6)).strftime("%Y-%m-%d")

        days = self._data["days"]
        total = float(sum(days.values()))
        week = float(
            sum(v for k, v in days.items() if week_start <= k <= today_key)
        )
        today_seconds = float(days.get(today_key, 0.0))

        books: List[Dict[str, Any]] = [
            {"path": k, "seconds": float(v.get("seconds", 0.0)),
             "last_read": v.get("last_read")}
            for k, v in self._data["books"].items()
        ]
        books.sort(key=lambda b: b["seconds"], reverse=True)
        return {
            "today_seconds": today_seconds,
            "week_seconds": week,
            "total_seconds": total,
            "books": books,
        }
