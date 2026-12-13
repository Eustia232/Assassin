"""Auto-scroll stepper: pure pixel math for the reader's auto-scroll mode.

Qt-free on purpose; MainWindow drives it from a QTimer and applies the
returned pixel delta to the chapter scrollbar.
"""

from typing import Union

SPEED_MIN_PX_S = 1.0
SPEED_MAX_PX_S = 500.0


class AutoScroller:
    """Accumulates elapsed time into whole-pixel scroll steps.

    ``tick(dt_s)`` returns the number of pixels to scroll for the elapsed
    ``dt_s`` seconds, carrying sub-pixel remainders across calls so slow
    speeds still make steady progress (e.g. 10 px/s at 100 ms ticks).
    """

    def __init__(self, speed_px_per_s: float = 40.0):
        self._remainder = 0.0
        self.speed = speed_px_per_s  # routed through the clamping setter

    @property
    def speed(self) -> float:
        """Current speed in pixels per second (clamped to 1..500)."""
        return self._speed

    @speed.setter
    def speed(self, value: Union[int, float]) -> None:
        self._speed = max(SPEED_MIN_PX_S, min(SPEED_MAX_PX_S, float(value)))

    def tick(self, dt_s: float) -> int:
        """Return whole pixels to scroll for ``dt_s`` elapsed seconds."""
        if dt_s <= 0:
            return 0
        total = self._speed * dt_s + self._remainder
        pixels = int(total)
        self._remainder = total - pixels
        return pixels

    def reset(self) -> None:
        """Drop the sub-pixel remainder (e.g. after a pause or chapter jump)."""
        self._remainder = 0.0
