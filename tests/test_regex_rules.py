import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from src.regex_rules import (
    DEFAULT_CHAPTER_REGEX,
    find_rule_for_book,
    list_rule_files,
    load_rule_pattern,
)


def test_list_rule_files_sorted(tmp_path: pathlib.Path) -> None:
    regex_dir = tmp_path / "regex"
    regex_dir.mkdir()
    (regex_dir / "b.txt").write_text("^B$", encoding="utf-8")
    (regex_dir / "a.txt").write_text("^A$", encoding="utf-8")
    (regex_dir / "note.md").write_text("ignore", encoding="utf-8")

    files = list_rule_files(regex_dir)

    assert [p.name for p in files] == ["a.txt", "b.txt"]


def test_load_rule_valid(tmp_path: pathlib.Path) -> None:
    regex_dir = tmp_path / "regex"
    regex_dir.mkdir()
    (regex_dir / "rule.txt").write_text(r"^第.*章$", encoding="utf-8")

    pattern, error = load_rule_pattern(regex_dir, "rule.txt")

    assert pattern == r"^第.*章$"
    assert error is None


def test_load_rule_empty_fallback(tmp_path: pathlib.Path) -> None:
    regex_dir = tmp_path / "regex"
    regex_dir.mkdir()
    (regex_dir / "empty.txt").write_text("\n", encoding="utf-8")

    pattern, error = load_rule_pattern(regex_dir, "empty.txt")

    assert pattern == DEFAULT_CHAPTER_REGEX
    assert error is not None


def test_load_rule_invalid_fallback(tmp_path: pathlib.Path) -> None:
    regex_dir = tmp_path / "regex"
    regex_dir.mkdir()
    (regex_dir / "bad.txt").write_text("(", encoding="utf-8")

    pattern, error = load_rule_pattern(regex_dir, "bad.txt")

    assert pattern == DEFAULT_CHAPTER_REGEX
    assert error is not None


def test_find_rule_for_book_matches_filename_prefix(tmp_path: pathlib.Path) -> None:
    regex_dir = tmp_path / "regex"
    regex_dir.mkdir()
    (regex_dir / "默认.txt").write_text("default", encoding="utf-8")
    (regex_dir / "雪国.txt").write_text("snow", encoding="utf-8")
    (regex_dir / "海边的卡夫卡.txt").write_text("kafka", encoding="utf-8")

    assert find_rule_for_book(tmp_path / "雪国.txt", regex_dir) == "雪国.txt"
    assert (
        find_rule_for_book(tmp_path / "海边的卡夫卡[lunarora.com].txt", regex_dir)
        == "海边的卡夫卡.txt"
    )
    assert find_rule_for_book(tmp_path / "未知的书.txt", regex_dir) is None
