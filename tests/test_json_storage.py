import json
from pathlib import Path

from src.json_storage import load_dict_with_backup, save_dict_with_backup


def test_save_writes_primary_and_backup(tmp_path: Path):
    path = tmp_path / "progress.json"
    data = {"book": {"chapter_index": 1, "bookmarks": []}}

    save_dict_with_backup(path, data)

    assert json.loads(path.read_text(encoding="utf-8")) == data
    backup = path.with_suffix(".json.bak")
    assert json.loads(backup.read_text(encoding="utf-8")) == data


def test_load_falls_back_to_backup_when_primary_is_zero_filled(tmp_path: Path):
    path = tmp_path / "progress.json"
    data = {"book": {"bookmarks": [{"id": "bm1", "name": "mark"}]}}
    save_dict_with_backup(path, data)
    path.write_bytes(b"\x00" * 1276)

    assert load_dict_with_backup(path) == data


def test_load_falls_back_to_backup_when_primary_is_missing(tmp_path: Path):
    path = tmp_path / "progress.json"
    data = {"book": {"chapter_index": 2}}
    backup = path.with_suffix(".json.bak")
    backup.write_text(json.dumps(data), encoding="utf-8")

    assert load_dict_with_backup(path) == data


def test_load_returns_empty_dict_when_all_candidates_are_invalid(tmp_path: Path):
    path = tmp_path / "progress.json"
    path.write_text("{ bad json", encoding="utf-8")
    path.with_suffix(".json.bak").write_bytes(b"\x00")

    assert load_dict_with_backup(path) == {}
