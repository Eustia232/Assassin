from typing import Optional
from pydantic import BaseModel, Field


DEFAULT_WHEEL_SCROLL_LINES = 3
WHEEL_SCROLL_LINES_MIN = 1
WHEEL_SCROLL_LINES_MAX = 20


class Chapter(BaseModel):
    title: str = Field(..., description="章节标题或段落索引")
    text: str = Field(..., description="章节正文")


class BookMeta(BaseModel):
    title: str
    author: Optional[str] = None
    path: str


class StyleSettings(BaseModel):
    font_family: str = "Noto Sans"
    font_size: int = 18
    line_height: float = 1.3
    wheel_scroll_lines: int = Field(
        DEFAULT_WHEEL_SCROLL_LINES,
        description="Number of text lines scrolled per mouse wheel notch",
    )
    text_color: str = "#111111"
    bg_color: str = "#FFFFFF"
    auto_hide_enabled: bool = True
    auto_hide_delay_ms: int = 600
    chapter_rule_file: str = "默认.txt"
