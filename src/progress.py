from pathlib import Path
import json
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from .app_paths import get_app_dir


class ProgressStore:
    """Simple per-book progress persistence using JSON per project.

    Stores a dict keyed by absolute path of book file ->
    {chapter_index, scroll_ratio, bookmarks: [
        {id, name, chapter_index, chapter_title, scroll_ratio, created_at}
    ]}
    """

    def __init__(self, path: Optional[Path] = None):
        app_dir = get_app_dir()
        self.path = path or (app_dir / "progress.json")
        self._data: Dict[str, Dict[str, Any]] = {}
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

    def save_progress(
        self,
        book_path: Path,
        chapter_index: int,
        scroll_ratio: float,
        now: Optional[float] = None,
    ) -> None:
        key = str(Path(book_path).resolve())
        rec = self._data.setdefault(key, {})
        rec["chapter_index"] = int(chapter_index)
        rec["scroll_ratio"] = max(0.0, min(1.0, float(scroll_ratio)))
        rec["updated_at"] = time.time() if now is None else float(now)
        try:
            self._atomic_write()
        except Exception:
            pass

    def add_bookmark(
        self,
        book_path: Path,
        name: str,
        chapter_index: int,
        chapter_title: str,
        scroll_ratio: float,
    ) -> str:
        key = str(Path(book_path).resolve())
        rec = self._data.setdefault(key, {})
        bookmark: Dict[str, Any] = {
            "id": uuid.uuid4().hex,
            "name": name,
            "chapter_index": chapter_index,
            "chapter_title": chapter_title,
            "scroll_ratio": scroll_ratio,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        rec.setdefault("bookmarks", []).append(bookmark)
        try:
            self._atomic_write()
        except Exception:
            pass
        return bookmark["id"]

    def remove_bookmark(self, book_path: Path, bookmark_id: str) -> bool:
        key = str(Path(book_path).resolve())
        rec = self._data.get(key)
        if not rec:
            return False
        bookmarks = rec.get("bookmarks", [])
        remaining = [b for b in bookmarks if b.get("id") != bookmark_id]
        if len(remaining) == len(bookmarks):
            return False
        rec["bookmarks"] = remaining
        try:
            self._atomic_write()
        except Exception:
            pass
        return True

    def get_bookmarks(self, book_path: Path) -> List[Dict[str, Any]]:
        rec = self._data.get(str(Path(book_path).resolve()), {})
        return rec.get("bookmarks", [])

    def list_all_bookmarks(self) -> List[Tuple[str, Dict[str, Any]]]:
        result: List[Tuple[str, Dict[str, Any]]] = []
        for key, rec in self._data.items():
            for bookmark in rec.get("bookmarks", []):
                result.append((key, bookmark))
        return result

    def get_progress(self, book_path: Path) -> Dict[str, Any]:
        return self._data.get(str(Path(book_path).resolve()), {})
