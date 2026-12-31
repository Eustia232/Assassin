from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication, QInputDialog  # noqa: E402

from src.ui.dialogs import BookListDialog, BookmarkListDialog  # noqa: E402


def _app():
    return QApplication.instance() or QApplication([])


def test_bookmark_list_dialog_renames_selected_entry(monkeypatch, tmp_path: Path):
    book = tmp_path / "book.txt"
    book.write_text("正文", encoding="utf-8")
    bookmark = {
        "id": "bm1",
        "name": "旧名字",
        "chapter_index": 0,
        "chapter_title": "第1章",
        "scroll_ratio": 0.2,
    }
    _app()
    dlg = BookmarkListDialog([(str(book.resolve()), bookmark)])
    dlg.list_widget.setCurrentRow(0)
    monkeypatch.setattr(
        QInputDialog,
        "getText",
        staticmethod(lambda *args, **kwargs: ("  新名字  ", True)),
    )

    dlg._rename_selected()

    assert dlg.renamed == [(str(book.resolve()), "bm1", "新名字")]
    assert bookmark["name"] == "新名字"
    assert dlg.list_widget.item(0).text().startswith("新名字")
    assert "旧名字" not in dlg.list_widget.item(0).text()


def test_bookmark_list_dialog_ignores_cancel_and_empty_name(monkeypatch, tmp_path):
    book = tmp_path / "book.txt"
    book.write_text("正文", encoding="utf-8")
    bookmark = {"id": "bm1", "name": "旧名字", "chapter_title": "第1章"}
    _app()
    dlg = BookmarkListDialog([(str(book.resolve()), bookmark)])
    dlg.list_widget.setCurrentRow(0)

    for answer in (("新名字", False), ("   ", True)):
        monkeypatch.setattr(
            QInputDialog,
            "getText",
            staticmethod(lambda *args, _a=answer, **kwargs: _a),
        )
        dlg._rename_selected()

    assert dlg.renamed == []
    assert bookmark["name"] == "旧名字"


def test_bookmark_list_dialog_uses_custom_book_title(tmp_path: Path):
    book = tmp_path / "re0.txt"
    book.write_text("正文", encoding="utf-8")
    bookmark = {"id": "bm1", "name": "书签", "chapter_title": "第1章"}
    _app()
    dlg = BookmarkListDialog(
        [(str(book.resolve()), bookmark)],
        title_for_path=lambda _path: "Re:Zero",
    )

    assert "Re:Zero" in dlg.list_widget.item(0).text()


def test_book_list_dialog_renames_selected_book(monkeypatch, tmp_path: Path):
    book = tmp_path / "re0  1-37.txt"
    book.write_text("正文", encoding="utf-8")
    rows = [
        {
            "path": str(book.resolve()),
            "title": "re0  1-37",
            "chapter_index": 0,
            "scroll_ratio": 0.0,
            "exists": True,
            "last_opened": "2026-12-30T17:50:31",
        }
    ]
    _app()
    dlg = BookListDialog(rows)
    dlg.list_widget.setCurrentRow(0)
    monkeypatch.setattr(
        QInputDialog,
        "getText",
        staticmethod(lambda *args, **kwargs: ("Re:Zero", True)),
    )

    dlg._rename_selected()

    assert dlg.renamed == [(str(book.resolve()), "Re:Zero")]
    assert rows[0]["title"] == "Re:Zero"
    assert dlg.list_widget.item(0).text().startswith("Re:Zero")
