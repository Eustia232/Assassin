from pathlib import Path

from src.presets import PresetStore, clamp_to_screen


VALID_PRESET = {
    "position": [100, 100],
    "size": [400, 500],
    "font_family": "Noto Sans",
    "font_size": 18,
    "text_color": "#111111",
    "line_height": 1.3,
    "bg_color": "#FFFFFF",
    "window_opacity": 1.0,
}


def test_save_and_get_roundtrip(tmp_path: Path):
    store = PresetStore(tmp_path / "presets.json")
    store.save_preset("dark", dict(VALID_PRESET))
    assert store.get_preset("dark") == VALID_PRESET
    assert "dark" in store.list_presets()


def test_save_overwrites_same_name(tmp_path: Path):
    store = PresetStore(tmp_path / "presets.json")
    store.save_preset("dark", dict(VALID_PRESET, font_size=18))
    store.save_preset("dark", dict(VALID_PRESET, font_size=24))
    assert store.list_presets() == ["dark"]
    assert store.get_preset("dark")["font_size"] == 24


def test_delete_preset(tmp_path: Path):
    store = PresetStore(tmp_path / "presets.json")
    store.save_preset("dark", dict(VALID_PRESET))
    assert store.delete_preset("dark") is True
    assert store.delete_preset("dark") is False
    assert store.list_presets() == []


def test_corrupt_file_tolerated(tmp_path: Path):
    p = tmp_path / "presets.json"
    p.write_text("{ bad", encoding="utf-8")
    store = PresetStore(p)  # must not raise
    assert store.list_presets() == []
    store.save_preset("dark", dict(VALID_PRESET))
    assert store.get_preset("dark") == VALID_PRESET


def test_invalid_color_sanitized(tmp_path: Path):
    store = PresetStore(tmp_path / "presets.json")
    data = dict(VALID_PRESET, text_color="javascript:x", bg_color="not-a-color")
    store.save_preset("dark", data)
    got = store.get_preset("dark")
    assert got["text_color"] == "#111111"
    assert got["bg_color"] == "#FFFFFF"


def test_numeric_clamps(tmp_path: Path):
    store = PresetStore(tmp_path / "presets.json")
    data = dict(VALID_PRESET, font_size=999, line_height=9.9, window_opacity=-5)
    store.save_preset("dark", data)
    got = store.get_preset("dark")
    assert got["font_size"] == 200
    assert got["line_height"] == 3.0
    assert got["window_opacity"] == 0.1


def test_clamp_to_screen():
    # window off-screen bottom-right, screen (left, top, w, h)
    x, y, w, h = clamp_to_screen(5000, 5000, 300, 200, (0, 0, 1920, 1080))
    assert x <= 1920 - 300
    assert y <= 1080 - 100
    assert (w, h) == (300, 200)
    # window fully inside the screen
    assert x >= 0 and y >= 0
    assert x + w <= 1920 and y + h <= 1080

    # window wider than the screen → snap to left, width preserved
    x2, y2, w2, h2 = clamp_to_screen(5000, 5000, 3000, 200, (0, 0, 1920, 1080))
    assert x2 == 0
    assert w2 == 3000
    assert y2 >= 0 and y2 + h2 <= 1080
