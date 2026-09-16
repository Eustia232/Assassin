import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from src.parser import read_text, split_into_chapters
from src.regex_rules import load_rule_pattern

PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
REGEX_DIR = PROJECT_ROOT / "assets" / "regex"

BOOK_XIANGCUN = PROJECT_ROOT / "assets" / "乡村教师[lunarora.com].txt"
BOOK_HUANGJIN = PROJECT_ROOT / "assets" / "黄金时代[lunarora.com].txt"
BOOK_JINGJI = PROJECT_ROOT / "assets" / "经济学原理(第8版).txt"
BOOK_RENLEI = PROJECT_ROOT / "assets" / "人类简史：从动物到上帝[lunarora.com].txt"
BOOK_KAFUKA = PROJECT_ROOT / "assets" / "海边的卡夫卡[lunarora.com].txt"

# rule file name -> (book path, minimum expected chapter count)
RULE_BOOKS = {
    "乡村教师.txt": (BOOK_XIANGCUN, 13),
    "黄金时代.txt": (BOOK_HUANGJIN, 11),
    "经济学原理.txt": (BOOK_JINGJI, 21),
    "人类简史.txt": (BOOK_RENLEI, 20),
    "海边的卡夫卡.txt": (BOOK_KAFUKA, 49),
}


def test_rule_files_load_without_error() -> None:
    for rule_name in RULE_BOOKS:
        pattern, error = load_rule_pattern(REGEX_DIR, rule_name)
        assert error is None, f"{rule_name}: {error}"
        assert pattern.strip()


def test_split_xiangcun_jiaoshi_sample() -> None:
    pattern, _ = load_rule_pattern(REGEX_DIR, "乡村教师.txt")
    text = "镜子\n正文里出现乡村教师四个字不算标题。\n\n流浪地球\n\n坍缩\n尾部"
    chaps = split_into_chapters(text, chapter_pattern=pattern)
    assert [c.title for c in chaps] == ["镜子", "流浪地球", "坍缩"]


def test_split_huangjin_shidai_sample() -> None:
    pattern, _ = load_rule_pattern(REGEX_DIR, "黄金时代.txt")
    text = "一\n我二十一岁时，正在云南插队。\n\n二\n后来的一切。\n\n十一\n结尾。"
    chaps = split_into_chapters(text, chapter_pattern=pattern)
    assert [c.title for c in chaps] == ["一", "二", "十一"]


def test_split_jingjixue_yuanli_sample() -> None:
    pattern, _ = load_rule_pattern(REGEX_DIR, "经济学原理.txt")
    text = (
        "第一章 经济学十大原理\n正文。\n"
        "第一章中所讨论的经济学十大原理之一是人们面临着交替关系。\n"
        "第二章 像经济学家一样思考\n正文。"
    )
    chaps = split_into_chapters(text, chapter_pattern=pattern)
    assert [c.title for c in chaps] == [
        "第一章 经济学十大原理",
        "第二章 像经济学家一样思考",
    ]


def test_split_renlei_jianshi_sample() -> None:
    pattern, _ = load_rule_pattern(REGEX_DIR, "人类简史.txt")
    text = (
        "第一章\n智人崛起。\n"
        "第一章提过，虽然智人早在10万年前就已经出现在东非。\n"
        "第二章\n农业革命。"
    )
    chaps = split_into_chapters(text, chapter_pattern=pattern)
    assert [c.title for c in chaps] == ["第一章", "第二章"]


def test_split_haibian_kafuka_sample_skips_toc() -> None:
    pattern, _ = load_rule_pattern(REGEX_DIR, "海边的卡夫卡.txt")
    text = (
        "目录\n\n"
        "第1章\n\n第2章\n\n第3章\n\n"
        "村上春树年谱\n\n序言内容。\n\n"
        "第1章\n正文一。\n\n"
        "第2章\n正文二。"
    )
    chaps = split_into_chapters(text, chapter_pattern=pattern)
    assert [c.title for c in chaps] == [
        "Intro",
        "村上春树年谱",
        "第1章",
        "第2章",
    ]


def test_split_haibian_kafuka_toc_interlude_entry() -> None:
    pattern, _ = load_rule_pattern(REGEX_DIR, "海边的卡夫卡.txt")
    text = "第46章\n\n叫乌鸦的少年\n\n第47章\n\n第46章\n正文。"
    chaps = split_into_chapters(text, chapter_pattern=pattern)
    assert [c.title for c in chaps] == ["Intro", "第46章"]


def test_patterns_tolerate_crlf_and_fullwidth_spaces() -> None:
    pattern, _ = load_rule_pattern(REGEX_DIR, "乡村教师.txt")
    text = "　镜子 \r\n正文。\r\n流浪地球\r\n尾部"
    chaps = split_into_chapters(text, chapter_pattern=pattern)
    assert [c.title for c in chaps] == ["镜子", "流浪地球"]


@pytest.mark.parametrize("rule_name", list(RULE_BOOKS))
def test_real_book_chapter_counts(rule_name: str) -> None:
    book_path, min_chapters = RULE_BOOKS[rule_name]
    if not book_path.exists():
        pytest.skip(f"book not present locally: {book_path.name}")
    pattern, error = load_rule_pattern(REGEX_DIR, rule_name)
    assert error is None
    text = read_text(book_path)
    chaps = split_into_chapters(text, chapter_pattern=pattern)
    assert len(chaps) >= min_chapters
