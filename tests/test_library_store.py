from pathlib import Path

from src.library import LibraryStore, build_book_rows
from src.progress import ProgressStore


def test_library_add_and_list(tmp_path: Path):
    p = tmp_path / "book.txt"
    p.write_text("第1章 测试\n内容", encoding="utf-8")

    lib = LibraryStore(path=tmp_path / "library.json")
    meta = lib.add_book(p)
    assert meta["title"]
    books = lib.list_books()
    assert any(b["path"] == str(p.resolve()) for b in books)


# ---- last_opened tracking (recent-books ordering) ----


def test_add_book_records_and_refreshes_last_opened(tmp_path: Path):
    p = tmp_path / "book.txt"
    p.write_text("第1章 测试\n内容", encoding="utf-8")

    lib = LibraryStore(path=tmp_path / "library.json")
    meta = lib.add_book(p, last_opened="2026-12-13T10:00:00")
    assert meta["last_opened"] == "2026-12-13T10:00:00"

    # Re-adding the same book refreshes the timestamp (persisted for reload)
    meta = lib.add_book(p, last_opened="2026-12-13T23:00:00")
    assert meta["last_opened"] == "2026-12-13T23:00:00"
    reloaded = LibraryStore(path=tmp_path / "library.json")
    assert reloaded.get_book(p)["last_opened"] == "2026-12-13T23:00:00"


def test_add_book_without_last_opened_defaults_to_now(tmp_path: Path):
    p = tmp_path / "book.txt"
    p.write_text("第1章 测试\n内容", encoding="utf-8")

    lib = LibraryStore(path=tmp_path / "library.json")
    meta = lib.add_book(p)
    assert isinstance(meta["last_opened"], str)
    assert meta["last_opened"]


# ---- head-only title sniffing (no full parse of large books) ----


def test_add_book_title_from_head_heading(tmp_path: Path):
    p = tmp_path / "small.txt"
    p.write_text("第1章 开头\n正文", encoding="utf-8")

    lib = LibraryStore(path=tmp_path / "library.json")
    # Default chapter regex has no capture group, so the sniffed heading is
    # the lazy `第.*?章` match ("第1章"), matching the old full-parse behavior.
    assert lib.add_book(p)["title"] == "第1章"


def test_add_book_title_sniff_reads_only_head(tmp_path: Path):
    """A heading beyond the 64KB sniff window must not be found (nor re-parsed)."""
    p = tmp_path / "late_heading.txt"
    p.write_text("无标题的序章内容，没有章节标题。\n" * 20000 + "\n第1章 很靠后\n",
                 encoding="utf-8")

    lib = LibraryStore(path=tmp_path / "library.json")
    assert lib.add_book(p)["title"] == "late_heading"


def test_add_book_prefers_stem_over_synthetic_chunk_title(tmp_path: Path):
    """Head with no heading used to yield 'Part 1' as the library title."""
    p = tmp_path / "plain.txt"
    p.write_text("就是一段没有任何标题记号的普通文本。\n" * 10, encoding="utf-8")

    lib = LibraryStore(path=tmp_path / "library.json")
    assert lib.add_book(p)["title"] == "plain"


# ---- rows for the book-list dialog (pure, Qt-free) ----


def _make_lib(tmp_path: Path) -> LibraryStore:
    return LibraryStore(path=tmp_path / "library.json")


def test_build_book_rows_recent_first_missing_last(tmp_path: Path):
    files = {}
    for name, stamp in (("a", "2026-12-13T10:00:00"), ("b", "2026-12-13T09:00:00"),
                        ("c", "2026-12-13T11:00:00")):
        p = tmp_path / f"{name}.txt"
        p.write_text("第1章 测试\n内容", encoding="utf-8")
        files[name] = p.resolve()

    lib = _make_lib(tmp_path)
    for name, stamp in (("a", "2026-12-13T10:00:00"), ("b", "2026-12-13T09:00:00"),
                        ("c", "2026-12-13T11:00:00")):
        lib.add_book(files[name], last_opened=stamp)
    # d: registered but its file is gone; e: never registered
    lib.add_book(tmp_path / "d.txt", last_opened="2026-12-13T12:00:00")

    rows = build_book_rows(lib, ProgressStore(path=tmp_path / "progress.json"))
    order = [r["path"] for r in rows]
    assert order == [str(files["c"]), str(files["a"]), str(files["b"]),
                     str(tmp_path / "d.txt")]
    assert rows[-1]["exists"] is False
    assert all(r["exists"] for r in rows[:-1])
    assert all(set(r) == {"path", "title", "chapter_index", "scroll_ratio",
                          "exists", "last_opened"} for r in rows)


def test_build_book_rows_stable_tiebreak_by_path(tmp_path: Path):
    p1 = tmp_path / "z.txt"
    p2 = tmp_path / "a.txt"
    for p in (p1, p2):
        p.write_text("第1章 测试\n内容", encoding="utf-8")
    lib = _make_lib(tmp_path)
    for p in (p1, p2):
        lib.add_book(p, last_opened="2026-12-13T10:00:00")

    rows = build_book_rows(lib, ProgressStore(path=tmp_path / "progress.json"))
    assert [r["path"] for r in rows] == [str(p2.resolve()), str(p1.resolve())]


def test_build_book_rows_includes_progress(tmp_path: Path):
    p = tmp_path / "book.txt"
    p.write_text("第1章 测试\n内容", encoding="utf-8")
    lib = _make_lib(tmp_path)
    lib.add_book(p)

    progress = ProgressStore(path=tmp_path / "progress.json")
    progress.save_progress(p, 3, 0.5)
    rows = build_book_rows(lib, progress)
    assert rows[0]["chapter_index"] == 3
    assert rows[0]["scroll_ratio"] == 0.5
