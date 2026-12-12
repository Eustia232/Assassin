from src.models import Chapter
from src.reader import (
    HL_COLOR_ACTIVE,
    HL_COLOR_NORMAL,
    ReaderCore,
    render_chapter_html,
)


def test_plain_render_unchanged_shape() -> None:
    chapter = Chapter(title="第一章", text="第一行\n第二行")
    html = render_chapter_html(chapter)
    assert html.startswith("<h2>")
    assert "</h2>\n<div>" in html
    assert "第一行<br/>第二行" in html


def test_escapes_html_specials() -> None:
    chapter = Chapter(title="t", text="a<b & c>d")
    html = render_chapter_html(chapter)
    assert "a<b" not in html
    assert "&lt;b" in html
    assert "<h2>" in html
    assert "<div>" in html


def test_highlight_span_and_anchor() -> None:
    chapter = Chapter(title="t", text="abc def")
    html = render_chapter_html(chapter, [(4, 7)])
    assert 'name="hl_0"' in html
    assert "background-color: #fff3b0" in html
    assert HL_COLOR_NORMAL == "#fff3b0"
    assert ">def<" in html


def test_active_highlight_color() -> None:
    chapter = Chapter(title="t", text="abc def")
    html = render_chapter_html(chapter, [(4, 7)], active=0)
    assert "#ff9800" in html
    assert HL_COLOR_ACTIVE == "#ff9800"


def test_multiple_highlights_multiple_anchors() -> None:
    chapter = Chapter(title="t", text="abcd")
    html = render_chapter_html(chapter, [(0, 1), (2, 3)])
    assert "hl_0" in html
    assert "hl_1" in html


def test_get_current_chapter_html_escaped() -> None:
    reader = ReaderCore()
    reader.chapters = [Chapter(title="t", text="<x>&y")]
    html = reader.get_current_chapter_html()
    assert "&lt;x" in html
    assert "<x" not in html
