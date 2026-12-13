"""Benchmark the Python text core, mirroring rust/assassin-core/examples/bench.rs.

Usage: uv run python scripts/bench_python_core.py <book.txt> [query] [runs]
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.parser import split_into_chapters  # noqa: E402
from src.regex_rules import DEFAULT_CHAPTER_REGEX  # noqa: E402
from src.text_search import SCOPE_BOOK, build_lowered_cache, find_matches  # noqa: E402


def main() -> None:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "TXT/《人类衰退之后》.txt")
    query = sys.argv[2] if len(sys.argv) > 2 else "人类"
    runs = int(sys.argv[3]) if len(sys.argv) > 3 else 10

    text = path.read_text(encoding="utf-8", errors="replace")
    print(f"book: {path.stat().st_size / 1e6:.1f} MB, {len(text)} chars")

    t0 = time.perf_counter()
    chapters = split_into_chapters(text, chapter_pattern=DEFAULT_CHAPTER_REGEX)
    t1 = time.perf_counter()
    print(f"split_into_chapters: {len(chapters)} chapters, {1000 * (t1 - t0):.0f} ms")

    cache = build_lowered_cache(chapters)

    t2 = time.perf_counter()
    total = 0
    for _ in range(runs):
        total += len(find_matches(chapters, query, SCOPE_BOOK, 0, lowered_texts=cache))
    t3 = time.perf_counter()
    print(
        f"whole-book search x{runs} for {query!r}: {total // runs} matches, "
        f"{(t3 - t2) * 1000 / runs:.1f} ms/run (cached)"
    )

    t4 = time.perf_counter()
    for _ in range(runs):
        find_matches(chapters, query, SCOPE_BOOK, 0)
    t5 = time.perf_counter()
    print(f"whole-book search uncached: {(t5 - t4) * 1000 / runs:.1f} ms/run")


if __name__ == "__main__":
    main()
