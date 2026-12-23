from pathlib import Path

from src.progress import ProgressStore


def test_save_and_load_ratio(tmp_path: Path):
    p = tmp_path / "book.txt"
    p.write_text("第1章 测试\n内容", encoding="utf-8")
    store = ProgressStore(path=tmp_path / "progress.json")
    store.save_progress(p, 1, 0.5)

    reloaded = ProgressStore(path=tmp_path / "progress.json")
    rec = reloaded.get_progress(p)
    assert rec["chapter_index"] == 1
    assert rec["scroll_ratio"] == 0.5
    assert "char_offset" not in rec


def test_add_bookmark_roundtrip(tmp_path: Path):
    p = tmp_path / "book.txt"
    p.write_text("第2章 标记\n内容", encoding="utf-8")
    store = ProgressStore(path=tmp_path / "progress.json")
    store.add_bookmark(p, "mark1", 2, "第二章", 0.3)

    reloaded = ProgressStore(path=tmp_path / "progress.json")
    bookmarks = reloaded.get_bookmarks(p)
    assert len(bookmarks) == 1
    bm = bookmarks[0]
    assert set(bm.keys()) == {
        "id",
        "name",
        "chapter_index",
        "chapter_title",
        "scroll_ratio",
        "created_at",
    }
    assert isinstance(bm["id"], str)
    assert bm["id"] != ""
    assert bm["name"] == "mark1"
    assert bm["chapter_index"] == 2
    assert bm["chapter_title"] == "第二章"
    assert bm["scroll_ratio"] == 0.3
    assert bm["created_at"]


def test_remove_bookmark(tmp_path: Path):
    p = tmp_path / "book.txt"
    p.write_text("内容", encoding="utf-8")
    store = ProgressStore(path=tmp_path / "progress.json")
    bookmark_id = store.add_bookmark(p, "mark1", 0, "第1章", 0.1)

    assert store.remove_bookmark(p, bookmark_id) is True
    assert store.remove_bookmark(p, bookmark_id) is False
    assert store.get_bookmarks(p) == []


def test_list_all_bookmarks_across_books(tmp_path: Path):
    p1 = tmp_path / "book1.txt"
    p1.write_text("书1", encoding="utf-8")
    p2 = tmp_path / "book2.txt"
    p2.write_text("书2", encoding="utf-8")
    store = ProgressStore(path=tmp_path / "progress.json")
    store.add_bookmark(p1, "b1", 0, "第1章", 0.1)
    store.add_bookmark(p2, "b2", 1, "第2章", 0.2)

    all_bookmarks = store.list_all_bookmarks()
    assert len(all_bookmarks) == 2
    path_keys = {path_str for path_str, _bm in all_bookmarks}
    assert path_keys == {str(Path(p1).resolve()), str(Path(p2).resolve())}


def test_load_corrupt_file_tolerated(tmp_path: Path):
    store_path = tmp_path / "progress.json"
    store_path.write_text("{ bad json", encoding="utf-8")
    store = ProgressStore(path=store_path)
    assert store.get_progress(tmp_path / "whatever.txt") == {}

    p = tmp_path / "book.txt"
    p.write_text("内容", encoding="utf-8")
    store.save_progress(p, 3, 0.75)
    reloaded = ProgressStore(path=store_path)
    rec = reloaded.get_progress(p)
    assert rec["chapter_index"] == 3
    assert rec["scroll_ratio"] == 0.75


def test_add_bookmark_to_unseen_book_creates_entry(tmp_path: Path):
    p = tmp_path / "book.txt"
    p.write_text("内容", encoding="utf-8")
    store = ProgressStore(path=tmp_path / "progress.json")
    bookmark_id = store.add_bookmark(p, "mark1", 0, "第1章", 0.0)

    assert bookmark_id
    assert len(store.get_bookmarks(p)) == 1


def test_save_progress_stamps_updated_at(tmp_path: Path):
    p = tmp_path / "book.txt"
    p.write_text("内容", encoding="utf-8")
    store = ProgressStore(path=tmp_path / "progress.json")
    store.save_progress(p, 1, 0.25, now=1234.5)
    reloaded = ProgressStore(path=tmp_path / "progress.json")
    assert reloaded.get_progress(p)["updated_at"] == 1234.5
