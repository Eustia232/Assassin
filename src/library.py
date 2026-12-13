import re
from datetime import datetime
from pathlib import Path
import json
from typing import Any, Dict, List, Optional

from .parser import split_into_chapters
from .regex_rules import DEFAULT_CHAPTER_REGEX
from .app_paths import get_app_dir

try:
    from charset_normalizer import from_bytes
except ImportError:
    from_bytes = None

# Title sniffing reads only the head of the file: importing a 20 MB book must
# not mean decoding it twice (once here, once at first open).
SNIFF_BYTES = 64 * 1024

# Synthetic titles from split_into_chapters' fallback chunking carry no
# information ("Intro", "Part 3"); prefer the file stem over those.
SYNTHETIC_TITLE_RE = re.compile(r"^(Intro|Part \d+)$")


def _decode_head(raw: bytes) -> str:
    if from_bytes is not None:
        result = from_bytes(raw).best()
        if result is not None:
            return str(result)
    for enc in ("utf-8", "gbk", "gb18030", "cp1252"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace")


def _sniff_title(file_path: Path) -> Optional[str]:
    """Best-effort first-chapter title from the file head (64KB), no full parse."""
    try:
        with file_path.open("rb") as f:
            raw = f.read(SNIFF_BYTES)
        head = _decode_head(raw)
        chapters = split_into_chapters(head, chapter_pattern=DEFAULT_CHAPTER_REGEX)
        if chapters:
            title = chapters[0].title.strip()
            if title and not SYNTHETIC_TITLE_RE.match(title):
                return title
    except Exception:
        pass
    return None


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
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            try:
                with self.path.open("r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    self._data = data
            except Exception:
                # keep empty on error
                self._data = {}

    def _atomic_write(self, data: Dict[str, Any]) -> None:
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        tmp.replace(self.path)

    def add_book(
        self,
        file_path: Path,
        title: Optional[str] = None,
        author: Optional[str] = None,
        last_opened: Optional[str] = None,
    ) -> Dict[str, Any]:
        p = Path(file_path).resolve()
        key = str(p)
        if title is None:
            title = _sniff_title(p)
        if not title:
            title = p.stem

        meta = {
            "title": title,
            "author": author,
            "path": key,
            "last_opened": last_opened or datetime.now().isoformat(timespec="seconds"),
        }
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

    def remove_book(self, file_path: Path) -> None:
        key = str(Path(file_path).resolve())
        if key in self._data:
            del self._data[key]
            try:
                self._atomic_write(self._data)
            except Exception:
                pass
