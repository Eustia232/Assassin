from typing import List, NamedTuple, Optional

from .models import Chapter

SCOPE_CHAPTER = "chapter"
SCOPE_BOOK = "book"


class TextMatch(NamedTuple):
    chapter_index: int
    char_offset: int


def build_lowered_cache(chapters: List[Chapter]) -> List[str]:
    """Precompute ``chapter.text.lower()`` for every chapter.

    Whole-book search re-lowers every chapter on each call; with the live
    search-as-you-type debounce this is one O(book) pass per keystroke.
    Callers build this once per book (and per chapter-rule change) and pass
    it to :func:`find_matches` via ``lowered_texts``.
    """
    return [chapter.text.lower() for chapter in chapters]


def find_matches(
    chapters: List[Chapter],
    query: str,
    scope: str,
    current_chapter_index: int,
    lowered_texts: Optional[List[str]] = None,
) -> List[TextMatch]:
    """Find non-overlapping, case-insensitive occurrences of query.

    Returns matches ordered by chapter then position; char_offset indexes the
    original chapter text. scope=SCOPE_CHAPTER restricts the search to
    chapters[current_chapter_index]; SCOPE_BOOK searches every chapter.
    An empty query, or an out-of-range current_chapter_index in chapter
    scope, yields no matches.

    lowered_texts is an optional per-chapter lowercase cache from
    :func:`build_lowered_cache`; when provided, chapters[i] is searched in
    lowered_texts[i] (falling back to lowering on the spot when the cache is
    shorter than chapters, so a stale cache can never produce wrong offsets).
    """
    if not query:
        return []
    needle = query.lower()
    if scope == SCOPE_CHAPTER:
        if not 0 <= current_chapter_index < len(chapters):
            return []
        targets = [(current_chapter_index, chapters[current_chapter_index])]
    else:
        targets = list(enumerate(chapters))

    matches: List[TextMatch] = []
    for chapter_index, chapter in targets:
        if lowered_texts is not None and chapter_index < len(lowered_texts):
            haystack = lowered_texts[chapter_index]
        else:
            haystack = chapter.text.lower()
        pos = 0
        while True:
            start = haystack.find(needle, pos)
            if start < 0:
                break
            matches.append(TextMatch(chapter_index=chapter_index, char_offset=start))
            pos = start + len(query)
    return matches
