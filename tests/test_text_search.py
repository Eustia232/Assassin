from src.models import Chapter
from src.text_search import (
    SCOPE_BOOK,
    SCOPE_CHAPTER,
    TextMatch,
    find_matches,
)


def test_case_insensitive_ascii() -> None:
    chapters = [Chapter(title="t", text="hello World hello")]
    matches = find_matches(chapters, "HELLO", SCOPE_BOOK, 0)
    assert [m.char_offset for m in matches] == [0, 12]
    assert all(m.chapter_index == 0 for m in matches)


def test_chinese_substring() -> None:
    chapters = [Chapter(title="t", text="第一章\n内容是测试")]
    matches = find_matches(chapters, "内容", SCOPE_BOOK, 0)
    assert len(matches) == 1
    assert matches[0].chapter_index == 0
    offset = matches[0].char_offset
    assert offset == 4
    assert chapters[0].text[offset : offset + len("内容")] == "内容"


def test_empty_query_returns_empty() -> None:
    chapters = [Chapter(title="t", text="hello world")]
    assert find_matches(chapters, "", SCOPE_BOOK, 0) == []
    assert find_matches(chapters, "", SCOPE_CHAPTER, 0) == []


def test_no_match_returns_empty() -> None:
    chapters = [Chapter(title="t", text="hello world")]
    assert find_matches(chapters, "xyz", SCOPE_BOOK, 0) == []


def test_chapter_scope_only_current() -> None:
    chapters = [
        Chapter(title="c0", text="alpha alpha"),
        Chapter(title="c1", text="beta alpha"),
        Chapter(title="c2", text="alpha alpha alpha"),
    ]
    matches = find_matches(chapters, "alpha", SCOPE_CHAPTER, 1)
    assert len(matches) == 1
    assert matches[0].chapter_index == 1
    assert matches[0].char_offset == 5


def test_book_scope_ordered_across_chapters() -> None:
    chapters = [
        Chapter(title="c0", text="foo bar foo"),
        Chapter(title="c1", text="no match here"),
        Chapter(title="c2", text="bar foo"),
    ]
    matches = find_matches(chapters, "foo", SCOPE_BOOK, 0)
    assert all(isinstance(m, TextMatch) for m in matches)
    keys = [(m.chapter_index, m.char_offset) for m in matches]
    assert keys == [(0, 0), (0, 8), (2, 4)]
    assert keys == sorted(keys)


def test_empty_chapter_list_returns_empty() -> None:
    assert find_matches([], "hello", SCOPE_BOOK, 0) == []
    assert find_matches([], "hello", SCOPE_CHAPTER, 0) == []


def test_chapter_scope_out_of_range_returns_empty() -> None:
    chapters = [Chapter(title="t", text="hello")]
    assert find_matches(chapters, "hello", SCOPE_CHAPTER, 5) == []
    assert find_matches(chapters, "hello", SCOPE_CHAPTER, -1) == []
