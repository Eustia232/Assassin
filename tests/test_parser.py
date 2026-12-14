import sys
import pathlib

# Ensure project root is on sys.path so `src` package is importable during tests
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from src.parser import split_into_chapters


def test_split_simple():
    text = "第1章 开始\n这里是正文。\n第2章 继续\n更多内容。"
    chaps = split_into_chapters(text)
    assert len(chaps) >= 2
    assert "第1章" in chaps[0].title


def test_split_with_custom_regex():
    text = "SECTION A\nAlpha\nSECTION B\nBeta"
    chaps = split_into_chapters(text, chapter_pattern=r"^SECTION\s+\w+")
    assert len(chaps) == 2
    assert chaps[0].title == "SECTION A"


import time  # noqa: E402


# ---- encoding detection fast path ----


def test_detect_encoding_utf8_fast_path(tmp_path):
    """A strict-valid UTF-8 file must be detected as utf-8 directly."""
    from src.parser import detect_encoding

    p = tmp_path / "book.txt"
    p.write_text("第1章 开始\n中文正文内容。\n" * 500, encoding="utf-8")
    assert detect_encoding(p) == "utf-8"


def test_detect_encoding_gbk_book_still_detected(tmp_path):
    """A GBK file (invalid as UTF-8) must resolve to gb18030 (strict superset).

    This also fixes a latent bug: charset_normalizer mis-detected small GBK
    files as cp949 (Korean), producing mojibake via errors="replace".
    """
    from src.parser import detect_encoding

    p = tmp_path / "gbk.txt"
    p.write_bytes("第1章 开始\n中文正文。\n".encode("gbk"))
    assert detect_encoding(p) == "gb18030"


def test_detect_encoding_read_roundtrip_gbk(tmp_path):
    """Text read via the detected GBK codec must round-trip."""
    from src.parser import detect_encoding, read_text

    original = "第1章 开始\n这是用 GBK 编码写的正文内容。"
    p = tmp_path / "gbk2.txt"
    p.write_bytes(original.encode("gbk"))
    assert read_text(p) == original


def test_detect_encoding_utf8_detection_is_fast(tmp_path):
    """The utf-8 fast path must skip charset_normalizer's full-file scan."""
    from src.parser import detect_encoding

    p = tmp_path / "big.txt"
    p.write_text("中文正文。\n" * 60000, encoding="utf-8")  # ~4MB
    t0 = time.perf_counter()
    detect_encoding(p)
    elapsed = (time.perf_counter() - t0) * 1000
    assert elapsed < 50, f"utf-8 detection took {elapsed:.0f} ms (charset_normalizer path?)"
