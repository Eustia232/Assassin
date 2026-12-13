"""Tests for the auto-scroll stepper (pure logic, no Qt)."""


from src.auto_scroll import AutoScroller


def test_default_speed_is_40():
    scroller = AutoScroller()
    assert scroller.speed == 40.0


def test_tick_returns_pixels_for_elapsed_time():
    scroller = AutoScroller(speed_px_per_s=40.0)
    assert scroller.tick(0.5) == 20


def test_tick_accumulates_fractional_pixels():
    scroller = AutoScroller(speed_px_per_s=10.0)
    # 10 px/s * 0.25 s = 2.5 px -> scrolls 2, carries 0.5
    assert scroller.tick(0.25) == 2
    # 2.5 + 0.5 carried = 3.0 -> scrolls 3, carries 0
    assert scroller.tick(0.25) == 3


def test_speed_is_clamped():
    scroller = AutoScroller(speed_px_per_s=0.0)
    assert scroller.speed == 1.0
    scroller.speed = 999.0
    assert scroller.speed == 500.0
    scroller.speed = 42.0
    assert scroller.speed == 42.0


def test_negative_dt_returns_zero():
    scroller = AutoScroller(speed_px_per_s=40.0)
    assert scroller.tick(-1.0) == 0


def test_zero_dt_returns_zero():
    scroller = AutoScroller(speed_px_per_s=40.0)
    assert scroller.tick(0.0) == 0


def test_auto_scroll_speed_setting_default():
    """The persisted default lives in settings_store defaults."""
    from src.settings_store import DEFAULT_SETTINGS

    assert DEFAULT_SETTINGS["auto_scroll_speed"] == 40
