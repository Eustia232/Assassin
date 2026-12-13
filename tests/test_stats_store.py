"""Tests for the reading-time statistics store (pure logic, no Qt)."""

import json
from pathlib import Path

import pytest

from src.stats import StatsStore

BOOK_A = "/books/a.txt"
BOOK_B = "/books/b.txt"


def _write(tmp_path: Path, payload: dict) -> Path:
    p = tmp_path / "stats.json"
    p.write_text(json.dumps(payload), encoding="utf-8")
    return p


def test_record_seconds_accumulates_per_day_and_book(tmp_path: Path) -> None:
    store = StatsStore(path=tmp_path / "stats.json")
    store.record_seconds(Path(BOOK_A), 30.0, today="2026-12-13")
    store.record_seconds(Path(BOOK_A), 10.0, today="2026-12-13")
    store.record_seconds(Path(BOOK_B), 45.0, today="2026-12-12")

    summary = store.summary(today="2026-12-13")
    assert summary["today_seconds"] == pytest.approx(40.0)
    assert summary["total_seconds"] == pytest.approx(85.0)
    books = {b["path"]: b["seconds"] for b in summary["books"]}
    assert books[BOOK_A] == pytest.approx(40.0)
    assert books[BOOK_B] == pytest.approx(45.0)
    assert summary["books"][0]["path"] == BOOK_B  # longest first


def test_summary_week_covers_last_seven_days(tmp_path: Path) -> None:
    store = StatsStore(path=tmp_path / "stats.json")
    store.record_seconds(Path(BOOK_A), 100.0, today="2026-12-06")  # 8 days ago
    store.record_seconds(Path(BOOK_A), 20.0, today="2026-12-07")   # 7 days ago
    store.record_seconds(Path(BOOK_B), 30.0, today="2026-12-13")   # today

    summary = store.summary(today="2026-12-13")
    assert summary["week_seconds"] == pytest.approx(50.0)  # 12-07..12-13
    assert summary["today_seconds"] == pytest.approx(30.0)


def test_record_seconds_rejects_negative(tmp_path: Path) -> None:
    store = StatsStore(path=tmp_path / "stats.json")
    with pytest.raises(ValueError):
        store.record_seconds(Path(BOOK_A), -1.0)


def test_record_seconds_without_book_only_counts_daily(tmp_path: Path) -> None:
    store = StatsStore(path=tmp_path / "stats.json")
    store.record_seconds(None, 15.0, today="2026-12-13")
    summary = store.summary(today="2026-12-13")
    assert summary["today_seconds"] == pytest.approx(15.0)
    assert summary["books"] == []


def test_record_seconds_stamps_last_read(tmp_path: Path) -> None:
    store = StatsStore(path=tmp_path / "stats.json")
    store.record_seconds(Path(BOOK_A), 5.0, today="2026-12-13", now="2026-12-13T22:00:00")
    assert store.summary()["books"][0]["last_read"] == "2026-12-13T22:00:00"


def test_corrupt_file_tolerated(tmp_path: Path) -> None:
    p = tmp_path / "stats.json"
    p.write_text("{not json", encoding="utf-8")
    store = StatsStore(path=p)
    store.record_seconds(Path(BOOK_A), 5.0, today="2026-12-13")
    assert store.summary(today="2026-12-13")["today_seconds"] == pytest.approx(5.0)


def test_non_dict_payload_tolerated(tmp_path: Path) -> None:
    p = _write(tmp_path, ["unexpected"])
    store = StatsStore(path=p)
    assert store.summary(today="2026-12-13")["today_seconds"] == pytest.approx(0.0)


def test_atomic_write_leaves_no_tmp_file(tmp_path: Path) -> None:
    store = StatsStore(path=tmp_path / "stats.json")
    store.record_seconds(Path(BOOK_A), 5.0, today="2026-12-13")
    assert (tmp_path / "stats.json").exists()
    assert not (tmp_path / "stats.json.tmp").exists()
    reloaded = StatsStore(path=tmp_path / "stats.json")
    assert reloaded.summary(today="2026-12-13")["today_seconds"] == pytest.approx(5.0)
