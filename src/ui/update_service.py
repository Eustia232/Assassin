"""Update state machine: check -> notify -> download+swap -> ready.

Pure orchestration: the network and filesystem work lives in ``src/updater``
and arrives here through two injectable callables (``check_fn`` /
``apply_fn``), which keeps this class fully testable offscreen without real
network access.

States (``state``) and their texts (``last_text``, also broadcast via the
``state_changed`` signal — rendered by the settings-dialog 更新 group):

- ``idle``        检查更新
- ``checking``    正在检查更新…
- ``latest``      当前已是最新 vX.Y.Z
- ``available``   发现新版本 vX.Y.Z（点击更新）
- ``downloading`` 正在下载更新…
- ``applying``    正在校验并换装…
- ``ready``       已就绪 vX.Y.Z，下次启动生效
- ``failed``      更新失败：<reason>

Stealth contract: nothing here opens a window or balloon — state changes
surface only as the settings-dialog row text. There is no tray icon (user
decision, v0.4.2). A failed *background* check falls back to ``idle``
silently; only a manual check surfaces ``failed``.

Threading: ``startup_check`` / ``manual_check`` / ``start_update`` spawn
daemon threads; the worker threads emit ``state_changed`` whose queued
connection delivers on the GUI thread. Worker threads never touch widgets.
"""

import sys
import threading
import time
from typing import Any, Callable, Optional, Tuple

from PySide6.QtCore import QObject, Signal

from src import updater
from src.app_version import APP_VERSION
from src.updater import ReleaseInfo, UpdateCheckResult
from src.settings_store import SettingsStore

CHECK_INTERVAL_S = 6 * 3600.0  # politeness toward the 60 req/h API budget
VALID_MODES = ("off", "notify", "auto")

_IDLE_TEXT = "检查更新"
_CHECKING_TEXT = "正在检查更新…"
_DOWNLOADING_TEXT = "正在下载更新…"
_APPLYING_TEXT = "正在校验并换装…"


def _default_check_fn() -> UpdateCheckResult:
    return updater.check_for_update(current_version=APP_VERSION)


class UpdateService(QObject):
    """Owns the update state machine; safe to construct in dev (inert)."""

    state_changed = Signal(str, str)  # (state, human-readable tray text)
    download_progress = Signal(int, int)  # (done bytes, total bytes; 0 = unknown)
    restart_requested = Signal()  # swap done: relaunch the (new) exe

    def __init__(
        self,
        app_dir: Any,
        settings_store: SettingsStore,
        check_fn: Callable[[], UpdateCheckResult] = _default_check_fn,
        apply_fn: Optional[Callable[[ReleaseInfo], Tuple[bool, Optional[str]]]] = None,
        is_frozen: Optional[bool] = None,
        clock: Callable[[], float] = time.time,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.app_dir = app_dir
        self.settings_store = settings_store
        self.check_fn = check_fn
        self.apply_fn = (
            apply_fn if apply_fn is not None else self._default_apply
        )
        self.is_frozen = (
            bool(getattr(sys, "frozen", False)) if is_frozen is None else is_frozen
        )
        self.clock = clock
        self.state = "idle"
        self.last_text = _IDLE_TEXT
        self.last_progress: Tuple[int, int] = (0, 0)
        self._last_release: Optional[ReleaseInfo] = None

    def _default_apply(self, release: ReleaseInfo) -> Tuple[bool, Optional[str]]:
        """Download -> optional checksum verify -> backup-and-swap."""
        assert release.windows_zip is not None  # guarded by start_update
        zip_path = updater.download_zip(
            release.windows_zip.url,
            self.app_dir,
            progress=self._emit_download_progress,
            total_bytes=int(release.windows_zip.size or 0),
        )
        if zip_path is None:
            return False, "下载失败（网络超时或磁盘不可写）"
        # The download bar is done; make the remaining verify/swap work
        # visible instead of leaving the dialog stuck on "正在下载更新…".
        self._set_state("applying", _APPLYING_TEXT)
        if release.checksums_url:
            checksums = updater.download_text(release.checksums_url)
            if checksums is not None and not updater.verify_zip_sha256(
                zip_path, checksums, release.windows_zip.name
            ):
                zip_path.unlink(missing_ok=True)
                return False, "校验和不匹配，已放弃安装"
        result = updater.stage_and_swap(self.app_dir, zip_path)
        if not result.ok:
            return False, result.error or "换装失败"
        return True, None

    # ---- public API -------------------------------------------------------

    def mode(self) -> str:
        return str(self.settings_store.get().get("update_mode", "notify"))

    def set_mode(self, mode: str) -> None:
        if mode in VALID_MODES:
            self.settings_store.save({"update_mode": mode}, debounce_ms=0)

    def request_restart(self) -> None:
        """Manual "立即重启生效" trigger (frozen builds only; inert in dev)."""
        if self.is_frozen:
            self.restart_requested.emit()

    def startup_check(self) -> None:
        """Silent background check for frozen builds; no-op otherwise."""
        if not self.is_frozen or self.mode() == "off":
            return
        if self.state in ("checking", "downloading", "applying"):
            return
        last = float(self.settings_store.get().get("update_last_checked", 0.0) or 0.0)
        if self.clock() - last < CHECK_INTERVAL_S:
            return
        self._spawn(self._check_worker, True)

    def manual_check(self) -> None:
        """User-initiated check: ignores freeze/mode/frequency gates."""
        if self.state in ("checking", "downloading", "applying"):
            return
        self._spawn(self._check_worker, False)

    def start_update(self) -> None:
        """Download + swap for the release found by the last check."""
        release = self._last_release
        if release is None or release.windows_zip is None:
            return
        if self.state in ("checking", "downloading", "applying"):
            return
        self.last_progress = (0, 0)  # a fresh download starts from zero
        self._set_state("downloading", _DOWNLOADING_TEXT)
        self._spawn(self._apply_worker, release)

    # ---- state machine core (synchronous, testable) ------------------------

    def _run_check(self, auto: bool) -> None:
        self._set_state("checking", _CHECKING_TEXT)
        try:
            result = self.check_fn()
        except Exception as exc:  # noqa: BLE001 — worker threads must not die
            result = UpdateCheckResult(
                release=None, is_update=False, error=str(exc) or exc.__class__.__name__
            )
        if result.release is None:
            if auto:
                # Background failure: stay quiet, try again on a later launch.
                self._set_state("idle", _IDLE_TEXT)
            else:
                reason = result.error or "未知错误"
                self._set_state("failed", f"更新失败：{reason}")
            return
        self.settings_store.save(
            {"update_last_checked": self.clock()}, debounce_ms=0
        )
        self._last_release = result.release
        if result.is_update:
            tag = result.release.tag_name
            self._set_state("available", f"发现新版本 {tag}（点击更新）")
            if auto and self.mode() == "auto":
                self.start_update()
        else:
            tag = result.release.tag_name or APP_VERSION
            self._set_state("latest", f"当前已是最新 {tag}")

    def _run_apply(self) -> None:
        release = self._last_release
        if release is None or release.windows_zip is None:
            return
        try:
            ok, error = self.apply_fn(release)
        except Exception as exc:  # noqa: BLE001 — worker threads must not die
            ok, error = False, str(exc) or exc.__class__.__name__
        if ok:
            self._set_state("ready", f"已就绪 {release.tag_name}，下次启动生效")
            # Silent-auto mode finishes the job: launch the new exe right
            # after the swap so the next launch is not required.
            if self.mode() == "auto" and self.is_frozen:
                self.restart_requested.emit()
        else:
            self._set_state("failed", f"更新失败：{error or '未知错误'}")

    # ---- threading glue ----------------------------------------------------

    def _spawn(self, fn: Callable[..., None], *args: Any) -> None:
        thread = threading.Thread(target=fn, args=args, daemon=True)
        thread.start()

    def _check_worker(self, auto: bool) -> None:
        self._run_check(auto)

    def _apply_worker(self, release: ReleaseInfo) -> None:
        self._run_apply()

    def _emit_download_progress(self, done: int, total: int) -> None:
        """Download progress hook (worker thread): cache + signal to GUI.

        The queued connection delivers on the GUI thread; the cache lets a
        freshly opened settings dialog replay the current progress.
        """
        self.last_progress = (int(done), int(total))
        self.download_progress.emit(int(done), int(total))

    def _set_state(self, state: str, text: str) -> None:
        self.state = state
        self.last_text = text
        self.state_changed.emit(state, text)
