import json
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


# ---- default title = txt filename; explicit rename wins and survives reopen ----


def test_add_book_title_defaults_to_filename_stem(tmp_path: Path):
    p = tmp_path / "re0  1-37.txt"
    p.write_text("第四卷 序章\n正文", encoding="utf-8")

    lib = LibraryStore(path=tmp_path / "library.json")
    meta = lib.add_book(p)

    assert meta["title"] == "re0  1-37"
    assert meta["title_custom"] is False


def test_rename_book_persists_and_survives_reopen(tmp_path: Path):
    p = tmp_path / "re0  1-37.txt"
    p.write_text("正文", encoding="utf-8")
    lib = LibraryStore(path=tmp_path / "library.json")
    lib.add_book(p)

    assert lib.rename_book(p, "Re:从零开始的异世界生活") is True
    assert lib.rename_book(p, "   ") is False

    reopened = LibraryStore(path=tmp_path / "library.json")
    assert reopened.get_book(p)["title"] == "Re:从零开始的异世界生活"
    assert reopened.add_book(p)["title"] == "Re:从零开始的异世界生活"


def test_legacy_auto_title_is_replaced_by_filename_on_reopen(tmp_path: Path):
    p = tmp_path / "re0  1-37.txt"
    p.write_text("正文", encoding="utf-8")
    legacy = {
        str(p.resolve()): {
            "title": "第四卷 序章",
            "author": None,
            "path": str(p.resolve()),
            "last_opened": "2026-12-30T17:50:31",
        }
    }
    (tmp_path / "library.json").write_text(
        json.dumps(legacy, ensure_ascii=False), encoding="utf-8"
    )

    lib = LibraryStore(path=tmp_path / "library.json")
    assert lib.add_book(p)["title"] == "re0  1-37"


def test_book_rule_binding_persists(tmp_path: Path):
    p = tmp_path / "雪国.txt"
    p.write_text("正文", encoding="utf-8")
    lib = LibraryStore(path=tmp_path / "library.json")
    lib.add_book(p)

    assert lib.get_book_rule(p) is None
    assert lib.set_book_rule(p, "雪国.txt") is True

    reopened = LibraryStore(path=tmp_path / "library.json")
    assert reopened.get_book_rule(p) == "雪国.txt"
    assert reopened.get_book(p)["chapter_rule_file"] == "雪国.txt"


def test_set_book_rule_upserts_missing_library_entry(tmp_path: Path):
    p = tmp_path / "book.txt"
    p.write_text("正文", encoding="utf-8")
    lib = LibraryStore(path=tmp_path / "library.json")

    assert lib.set_book_rule(p, "雪国.txt") is True

    meta = lib.get_book(p)
    assert meta is not None
    assert meta["title"] == "book"
    assert lib.get_book_rule(p) == "雪国.txt"


def test_library_recovers_from_zero_filled_primary(tmp_path: Path):
    p = tmp_path / "book.txt"
    p.write_text("正文", encoding="utf-8")
    lib = LibraryStore(path=tmp_path / "library.json")
    lib.add_book(p, title="保留的书名")
    (tmp_path / "library.json").write_bytes(b"\x00" * 128)

    reopened = LibraryStore(path=tmp_path / "library.json")
    assert reopened.get_book(p)["title"] == "保留的书名"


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
