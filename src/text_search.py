from typing import List, NamedTuple

from .models import Chapter

SCOPE_CHAPTER = "chapter"
SCOPE_BOOK = "book"


class TextMatch(NamedTuple):
    chapter_index: int
    char_offset: int


def find_matches(
    chapters: List[Chapter], query: str, scope: str, current_chapter_index: int
) -> List[TextMatch]:
    """Find non-overlapping, case-insensitive occurrences of query.

    Returns matches ordered by chapter then position; char_offset indexes the
    original chapter text. scope=SCOPE_CHAPTER restricts the search to
    chapters[current_chapter_index]; SCOPE_BOOK searches every chapter.
    An empty query, or an out-of-range current_chapter_index in chapter
    scope, yields no matches.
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
        haystack = chapter.text.lower()
        pos = 0
        while True:
            start = haystack.find(needle, pos)
            if start < 0:
                break
            matches.append(TextMatch(chapter_index=chapter_index, char_offset=start))
            pos = start + len(query)
    return matches
