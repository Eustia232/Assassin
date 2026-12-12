from pathlib import Path
from typing import List, Optional, Tuple
from .parser import read_text, split_into_chapters
from .models import Chapter

HL_COLOR_NORMAL = "#fff3b0"
HL_COLOR_ACTIVE = "#ff9800"


def escape_html(text: str) -> str:
    """Escape &, < and > for safe HTML embedding (& must be replaced first)."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _escape_body(segment: str) -> str:
    """Escape a raw text segment, then turn newlines into <br/>."""
    return escape_html(segment).replace("\n", "<br/>")


def render_chapter_html(
    chapter: Chapter,
    highlights: Optional[List[Tuple[int, int]]] = None,
    active: int = -1,
) -> str:
    """Render a chapter as an HTML fragment with optional highlights.

    highlights are (start, end) half-open intervals into the raw chapter
    text, sorted ascending by start and non-overlapping. Highlight i is
    wrapped in an <a name="hl_i"></a> anchor followed by a span with a
    background color; i == active uses HL_COLOR_ACTIVE instead of
    HL_COLOR_NORMAL. Text is escaped after slicing, so highlight offsets
    always refer to positions in the raw (unescaped) text.
    """
    parts: List[str] = []
    cursor = 0
    for i, (start, end) in enumerate(highlights or []):
        parts.append(_escape_body(chapter.text[cursor:start]))
        color = HL_COLOR_ACTIVE if i == active else HL_COLOR_NORMAL
        parts.append(
            f'<a name="hl_{i}"></a><span style="background-color: {color}">'
            f"{_escape_body(chapter.text[start:end])}</span>"
        )
        cursor = end
    parts.append(_escape_body(chapter.text[cursor:]))
    return f"<h2>{escape_html(chapter.title)}</h2>\n<div>{''.join(parts)}</div>"


class ReaderCore:
    def __init__(self):
        self.chapters: List[Chapter] = []
        self.current_index: int = 0

    def load_txt(self, file_path: Path, chapter_pattern: Optional[str] = None) -> None:
        text = read_text(file_path)
        self.chapters = split_into_chapters(text, chapter_pattern=chapter_pattern)
        self.current_index = 0

    def get_current_chapter_html(self) -> str:
        if not self.chapters:
            return ""
        chap = self.chapters[self.current_index]
        return render_chapter_html(chap, None)

    def next_chapter(self) -> bool:
        """Move to next chapter. Returns True if moved, False if already at last."""
        if not self.chapters:
            return False
        if self.current_index < len(self.chapters) - 1:
            self.current_index += 1
            return True
        return False

    def prev_chapter(self) -> bool:
        """Move to previous chapter. Returns True if moved, False if already at first."""
        if not self.chapters:
            return False
        if self.current_index > 0:
            self.current_index -= 1
            return True
        return False

    def get_chapter_count(self) -> int:
        """Return total number of chapters."""
        return len(self.chapters)

    def get_current_chapter_index(self) -> int:
        """Return current chapter index (0-based)."""
        return self.current_index

    def set_chapter_index(self, index: int) -> bool:
        """Set current chapter index. Returns True if valid, False otherwise."""
        if not self.chapters:
            return False
        if 0 <= index < len(self.chapters):
            self.current_index = index
            return True
        return False
