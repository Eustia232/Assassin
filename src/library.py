from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from .app_paths import get_app_dir
from .json_storage import (
    load_dict_with_backup_status,
    save_dict_respecting_load,
)


def build_book_rows(
    library: "LibraryStore", progress_store: Any
) -> List[Dict[str, Any]]:
    """Rows for the book-list dialog; sorted recently-opened first, missing files last.

    Qt-free on purpose so ordering can be tested without widgets.
    progress_store only needs ``get_progress(path)`` (duck-typed, typically
    :class:`src.progress.ProgressStore`).
    """
    rows: List[Dict[str, Any]] = []
    for meta in library.list_books():
        path_str = str(meta.get("path", ""))
        path = Path(path_str)
        progress = progress_store.get_progress(path) if path_str else {}
        rows.append(
            {
                "path": path_str,
                "title": str(meta.get("title") or path.stem or path_str),
                "chapter_index": int(progress.get("chapter_index", 0)),
                "scroll_ratio": float(progress.get("scroll_ratio", 0.0)),
                "exists": path.exists(),
                "last_opened": str(meta.get("last_opened", "")),
            }
        )
    # Recently-opened first (descending last_opened), stable on ascending path
    # for equal timestamps (two-pass stable sort); rows whose file is gone
    # sink to the end regardless of timestamps.
    existing = [r for r in rows if r["exists"]]
    missing = [r for r in rows if not r["exists"]]
    for group in (existing, missing):
        group.sort(key=lambda r: r["path"])
        group.sort(key=lambda r: r["last_opened"], reverse=True)
    return existing + missing


class LibraryStore:
    """A minimal library index stored as JSON. Stores basic metadata for imported books.

    This is intentionally simple: keys are resolved absolute paths as strings.
    """

    def __init__(self, path: Optional[Path] = None):
        app_dir = get_app_dir()
        self.path = path or (app_dir / "library.json")
        self._data: Dict[str, Dict[str, Any]] = {}
        self._load_status = "missing"
        self._load()

    def _load(self) -> None:
        self._data, self._load_status = load_dict_with_backup_status(self.path)

    def _atomic_write(self, data: Dict[str, Any]) -> None:
        self._load_status = save_dict_respecting_load(
            self.path, data, self._load_status
        )

    def add_book(
        self,
        file_path: Path,
        title: Optional[str] = None,
        author: Optional[str] = None,
        last_opened: Optional[str] = None,
    ) -> Dict[str, Any]:
        p = Path(file_path).resolve()
        key = str(p)
        existing = self._data.get(key, {})
        if title is not None and str(title).strip():
            resolved_title = str(title).strip()
            title_custom = True
        elif existing.get("title_custom") and existing.get("title"):
            resolved_title = str(existing["title"])
            title_custom = True
        else:
            resolved_title = p.stem or key
            title_custom = False

        meta = dict(existing)
        meta.update({
            "title": resolved_title,
            "title_custom": title_custom,
            "author": author if author is not None else existing.get("author"),
            "path": key,
            "last_opened": last_opened or datetime.now().isoformat(timespec="seconds"),
        })
        self._data[key] = meta
        try:
            self._atomic_write(self._data)
        except Exception:
            pass
        return meta

    def list_books(self) -> List[Dict[str, Any]]:
        return list(self._data.values())

    def get_book(self, file_path: Path) -> Optional[Dict[str, Any]]:
        key = str(Path(file_path).resolve())
        return self._data.get(key)

    def rename_book(self, file_path: Path, new_title: str) -> bool:
        """Persist a custom title; reopening the book must not overwrite it."""
        key = str(Path(file_path).resolve())
        meta = self._data.get(key)
        if meta is None:
            return False
        title = str(new_title).strip()
        if not title:
            return False
        if meta.get("title") == title and meta.get("title_custom") is True:
            return True
        meta["title"] = title
        meta["title_custom"] = True
        try:
            self._atomic_write(self._data)
        except Exception:
            return False
        return True

    def set_book_rule(self, file_path: Path, rule_file: str) -> bool:
        """Bind a chapter regex rule file to one book (empty clears it)."""
        key = str(Path(file_path).resolve())
        meta = self._data.get(key)
        if meta is None:
            meta = {
                "title": Path(file_path).stem or key,
                "title_custom": False,
                "path": key,
                "last_opened": datetime.now().isoformat(timespec="seconds"),
            }
            self._data[key] = meta
        rule = str(rule_file).strip()
        if rule:
            meta["chapter_rule_file"] = rule
        else:
            meta.pop("chapter_rule_file", None)
        try:
            self._atomic_write(self._data)
        except Exception:
            return False
        return True

    def get_book_rule(self, file_path: Path) -> Optional[str]:
        key = str(Path(file_path).resolve())
        meta = self._data.get(key)
        if not meta:
            return None
        rule = meta.get("chapter_rule_file")
        if not isinstance(rule, str) or not rule.strip():
            return None
        return rule

    def remove_book(self, file_path: Path) -> None:
        key = str(Path(file_path).resolve())
        if key in self._data:
            del self._data[key]
            try:
                self._atomic_write(self._data)
            except Exception:
                pass
