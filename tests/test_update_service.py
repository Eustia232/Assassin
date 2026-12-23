"""UpdateService state-machine tests: injected fakes, no real network.

The service orchestrates check -> notify -> download+swap -> ready entirely
through two injectable callables (check_fn / apply_fn), so the tray-side
state machine is verified deterministically here. One test exercises the
real threaded path (daemon thread + queued signal), the rest drive the
synchronous core.
"""

import time
import threading

import pytest

pytest.importorskip("PySide6.QtCore")

from PySide6.QtCore import QCoreApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from src.settings_store import SettingsStore  # noqa: E402
from src import updater as updater_mod  # noqa: E402
from src.updater import ReleaseInfo, UpdateAsset, UpdateCheckResult  # noqa: E402
from src.ui.update_service import UpdateService  # noqa: E402

RELEASE = ReleaseInfo(
    tag_name="v0.4.0",
    windows_zip=UpdateAsset(
        name="Assassin-v0.4.0-windows.zip",
        url="https://example.invalid/win.zip",
        size=55_000_000,
    ),
    checksums_url=None,
)

CHECK_OK = UpdateCheckResult(release=RELEASE, is_update=True, error=None)
CHECK_LATEST = UpdateCheckResult(
    release=ReleaseInfo("v0.3.1", None, None), is_update=False, error=None
)
CHECK_FAIL = UpdateCheckResult(release=None, is_update=False, error="网络超时")


@pytest.fixture
def app(qapp=None):
    return QApplication.instance() or QApplication([])


def pump(app, cond, timeout_s=3.0):
    """Pump the event loop until cond() is true (for the threaded path)."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


class Recorder:
    def __init__(self, value):
        self.value = value
        self.calls = []

    def __call__(self, *args):
        self.calls.append(args)
        return self.value


def make_service(tmp_path, check_result=CHECK_OK, apply_result=(True, None),
                 is_frozen=True, clock=None, **kwargs):
    store = SettingsStore(tmp_path / "settings.json")
    check = Recorder(check_result)
    apply = Recorder(apply_result)
    svc = UpdateService(
        tmp_path,
        store,
        check_fn=check,
        apply_fn=apply,
        is_frozen=is_frozen,
        clock=clock or (lambda: 1_000_000.0),
        **kwargs,
    )
    return svc, check, apply, store


def test_startup_check_skipped_when_not_frozen(tmp_path, app):
    svc, check, apply, _ = make_service(tmp_path, is_frozen=False)
    svc.startup_check()
    assert check.calls == []
    assert svc.state == "idle"


def test_startup_check_skipped_when_mode_off(tmp_path, app):
    svc, check, apply, store = make_service(tmp_path)
    store.save({"update_mode": "off"}, debounce_ms=0)
    svc.startup_check()
    assert check.calls == []


def test_startup_check_frequency_gate(tmp_path, app):
    clock_value = 1_000_000.0
    svc, check, _, store = make_service(
        tmp_path, clock=lambda: clock_value
    )
    store.save({"update_last_checked": clock_value - 100.0}, debounce_ms=0)
    svc.startup_check()
    assert check.calls == [], "a check 100s ago must be inside the 6h gate"

    store.save({"update_last_checked": clock_value - 7 * 3600.0}, debounce_ms=0)
    svc.startup_check()
    assert pump(app, lambda: len(check.calls) == 1), (
        "a check 7h ago must fall outside the gate"
    )


def test_manual_check_ignores_freeze_and_mode(tmp_path, app):
    svc, check, _, store = make_service(tmp_path, is_frozen=False)
    store.save({"update_mode": "off"}, debounce_ms=0)
    svc.manual_check()
    assert pump(app, lambda: len(check.calls) == 1)


def test_run_check_available_emits_state_and_stamps_timestamp(tmp_path, app):
    svc, _, _, store = make_service(tmp_path)
    seen = []
    svc.state_changed.connect(lambda s, t: seen.append((s, t)))
    svc._run_check(auto=True)
    assert svc.state == "available"
    assert seen[-1][0] == "available"
    assert "v0.4.0" in seen[-1][1]
    assert store.get()["update_last_checked"] == 1_000_000.0


def test_run_check_latest_version_state(tmp_path, app):
    svc, _, _, _ = make_service(tmp_path, check_result=CHECK_LATEST)
    svc._run_check(auto=True)
    assert svc.state == "latest"


def test_check_failure_auto_is_silent_and_unstamped(tmp_path, app):
    """Background failure must fall back to idle (no tray noise)."""
    svc, _, _, store = make_service(tmp_path, check_result=CHECK_FAIL)
    svc._run_check(auto=True)
    assert svc.state == "idle"
    assert "update_last_checked" not in store.get()


def test_check_failure_manual_is_visible(tmp_path, app):
    svc, _, _, _ = make_service(tmp_path, check_result=CHECK_FAIL)
    svc._run_check(auto=False)
    assert svc.state == "failed"
    assert "网络超时" in svc.last_text


def test_start_update_success_reaches_ready(tmp_path, app):
    svc, _, apply, _ = make_service(tmp_path)
    svc._run_check(auto=True)  # populates _last_release, state available
    svc._run_apply()
    assert len(apply.calls) == 1
    assert apply.calls[0][0].tag_name == "v0.4.0"
    assert svc.state == "ready"
    assert "v0.4.0" in svc.last_text


def test_start_update_failure_state(tmp_path, app):
    svc, _, _, _ = make_service(
        tmp_path, apply_result=(False, "disk full")
    )
    svc._run_check(auto=True)
    svc._run_apply()
    assert svc.state == "failed"
    assert "disk full" in svc.last_text


def test_manual_check_dispatch_by_state(tmp_path, app):
    svc, check, apply, _ = make_service(tmp_path)

    svc.state = "idle"
    svc.manual_check()
    assert pump(app, lambda: len(check.calls) == 1) and apply.calls == []

    svc._run_check(auto=True)  # -> available
    svc.start_update()
    assert pump(app, lambda: len(apply.calls) == 1)

    svc.state = "downloading"
    svc.start_update()
    assert len(apply.calls) == 1, "busy states must not re-trigger"


def test_auto_mode_runs_apply_after_check(tmp_path, app):
    """notify vs auto: auto proceeds to download+swap without a click."""
    svc, check, apply, store = make_service(tmp_path)
    store.save({"update_mode": "auto"}, debounce_ms=0)
    svc._run_check(auto=True)
    assert pump(app, lambda: len(apply.calls) == 1 and svc.state == "ready")


def test_notify_mode_waits_for_click(tmp_path, app):
    svc, _, apply, store = make_service(tmp_path)
    store.save({"update_mode": "notify"}, debounce_ms=0)
    svc._run_check(auto=True)
    assert apply.calls == [] and svc.state == "available"


def test_set_mode_persists_and_validates(tmp_path, app):
    svc, _, _, store = make_service(tmp_path)
    svc.set_mode("off")
    assert store.get()["update_mode"] == "off"
    svc.set_mode("bogus")
    assert store.get()["update_mode"] == "off", "invalid mode must be ignored"
    svc.set_mode("auto")
    assert store.get()["update_mode"] == "auto"


def test_threaded_startup_check_lands_ready_in_auto_mode(tmp_path, app):
    """The real path: daemon thread -> queued signal -> apply thread -> ready."""
    svc, check, apply, store = make_service(tmp_path)
    store.save({"update_mode": "auto"}, debounce_ms=0)
    svc.startup_check()
    reached = pump(app, lambda: svc.state == "ready")
    assert reached, f"state stuck at {svc.state!r}: {svc.last_text!r}"
    assert len(check.calls) == 1
    assert len(apply.calls) == 1
    assert store.get()["update_last_checked"] == 1_000_000.0


def test_no_update_available_never_applies(tmp_path, app):
    svc, check, apply, _ = make_service(tmp_path, check_result=CHECK_LATEST)
    svc._run_check(auto=True)
    assert apply.calls == []
    assert svc.state == "latest"


# ---- _default_apply glue (the real download→verify→swap pipeline) ----


def _glue_release(tmp_path):
    """ReleaseInfo WITH a checksums asset + a fake downloaded zip on disk."""
    zip_path = tmp_path / "Assassin-update.zip"
    zip_path.write_bytes(b"fake zip bytes")
    release = ReleaseInfo(
        tag_name="v0.4.0",
        windows_zip=UpdateAsset(
            name="Assassin-v0.4.0-windows.zip",
            url="https://example.invalid/win.zip",
            size=55_000_000,
        ),
        checksums_url="https://example.invalid/checksums.txt",
    )
    return release, zip_path


def test_default_apply_checksum_mismatch_aborts_and_cleans_zip(tmp_path, app, monkeypatch):
    release, zip_path = _glue_release(tmp_path)
    calls = {}

    monkeypatch.setattr(
        updater_mod, "download_zip",
        lambda url, dest_dir, **kw: calls.setdefault("dl", (url, dest_dir)) and zip_path,
    )
    monkeypatch.setattr(
        updater_mod, "download_text", lambda url, **kw: "deadbeef  " + release.windows_zip.name
    )
    monkeypatch.setattr(updater_mod, "verify_zip_sha256", lambda *a, **kw: False)
    swap_calls = []
    monkeypatch.setattr(updater_mod, "stage_and_swap", lambda *a: swap_calls.append(a))

    svc, _, _, _ = make_service(tmp_path)
    ok, error = svc._default_apply(release)

    assert ok is False
    assert "校验和不匹配" in error
    assert not zip_path.exists(), "rejected zip must be deleted"
    assert swap_calls == [], "swap must not run when verification fails"
    assert calls["dl"] == (release.windows_zip.url, tmp_path)


def test_default_apply_without_checksums_asset_skips_verify(tmp_path, app, monkeypatch):
    release, zip_path = _glue_release(tmp_path)
    release = release.__class__(  # checksums_url=None
        tag_name=release.tag_name,
        windows_zip=release.windows_zip,
        checksums_url=None,
    )
    text_calls = []
    monkeypatch.setattr(updater_mod, "download_zip", lambda url, dest_dir, **kw: zip_path)
    monkeypatch.setattr(
        updater_mod, "download_text", lambda url, **kw: text_calls.append(url) or "x"
    )

    def fake_swap(*a, **kw):
        from src.updater import SwapResult

        return SwapResult(True, None)

    monkeypatch.setattr(updater_mod, "stage_and_swap", fake_swap)

    svc, _, _, _ = make_service(tmp_path)
    ok, error = svc._default_apply(release)

    assert (ok, error) == (True, None)
    assert text_calls == [], "no checksums asset → no verify download"


def test_default_apply_success_verifies_asset_name_and_swaps(tmp_path, app, monkeypatch):
    release, zip_path = _glue_release(tmp_path)
    verify_args = {}
    swap_args = {}

    monkeypatch.setattr(updater_mod, "download_zip", lambda url, dest_dir, **kw: zip_path)
    monkeypatch.setattr(
        updater_mod, "download_text", lambda url, **kw: "hash  " + release.windows_zip.name
    )

    def fake_verify(zp, text, asset_name, **kw):
        verify_args["args"] = (zp, text, asset_name)
        return True

    def fake_swap(app_dir, zp, **kw):
        swap_args["args"] = (app_dir, zp)
        from src.updater import SwapResult

        return SwapResult(True, None)

    monkeypatch.setattr(updater_mod, "verify_zip_sha256", fake_verify)
    monkeypatch.setattr(updater_mod, "stage_and_swap", fake_swap)

    svc, _, _, _ = make_service(tmp_path)
    ok, error = svc._default_apply(release)

    assert (ok, error) == (True, None)
    assert verify_args["args"][2] == release.windows_zip.name, (
        "must verify against the release asset name, not a local filename"
    )
    assert swap_args["args"] == (svc.app_dir, zip_path)


# ---- download progress (v0.4.4) ----


def test_default_apply_emits_and_caches_download_progress(tmp_path, app, monkeypatch):
    release, zip_path = _glue_release(tmp_path)
    captured = {}

    def fake_download_zip(url, dest_dir, **kw):
        captured.update(kw)
        kw["progress"](1024, 55_000_000)
        return zip_path

    monkeypatch.setattr(updater_mod, "download_zip", fake_download_zip)

    def fake_swap(*a, **kw):
        from src.updater import SwapResult

        return SwapResult(True, None)

    monkeypatch.setattr(updater_mod, "stage_and_swap", fake_swap)

    svc, _, _, _ = make_service(tmp_path)
    seen = []
    svc.download_progress.connect(lambda done, total: seen.append((done, total)))
    ok, error = svc._default_apply(release)

    assert (ok, error) == (True, None)
    assert seen == [(1024, 55_000_000)], "worker-side progress must emit the signal"
    assert svc.last_progress == (1024, 55_000_000)
    assert captured["total_bytes"] == release.windows_zip.size
    assert callable(captured["progress"])


def test_start_update_resets_last_progress(tmp_path, app):
    """start_update 必须把 last_progress 归零（确定性：门控住 apply 线程）。"""
    release_gate = threading.Event()
    entered = threading.Event()

    def gated_apply(release):
        entered.set()
        release_gate.wait(3.0)
        return (True, None)

    store = SettingsStore(tmp_path / "settings.json")
    svc = UpdateService(
        tmp_path,
        store,
        check_fn=Recorder(CHECK_OK),
        apply_fn=gated_apply,
        is_frozen=True,
        clock=lambda: 1_000_000.0,
    )
    svc._last_release = RELEASE
    svc.last_progress = (99, 100)
    svc.start_update()
    assert svc.last_progress == (0, 0), "a fresh download starts from zero"
    assert svc.state == "downloading"
    assert pump(app, lambda: entered.is_set()), "worker must be inside gated_apply"
    release_gate.set()
    assert pump(app, lambda: svc.state == "ready")


# ---- hardening (v0.4.6): applying state + worker exception convergence ----


def test_default_apply_sets_applying_state_before_swap(tmp_path, app, monkeypatch):
    release, zip_path = _glue_release(tmp_path)
    seen = {}

    monkeypatch.setattr(updater_mod, "download_zip", lambda url, dest_dir, **kw: zip_path)
    monkeypatch.setattr(
        updater_mod, "download_text", lambda url, **kw: "hash  " + release.windows_zip.name
    )
    monkeypatch.setattr(updater_mod, "verify_zip_sha256", lambda *a, **kw: True)

    def fake_swap(*a, **kw):
        from src.updater import SwapResult

        seen["state"] = svc.state
        seen["text"] = svc.last_text
        return SwapResult(True, None)

    monkeypatch.setattr(updater_mod, "stage_and_swap", fake_swap)
    svc, _, _, _ = make_service(tmp_path)
    ok, error = svc._default_apply(release)

    assert (ok, error) == (True, None)
    assert seen["state"] == "applying"
    assert "校验" in seen["text"]


def test_apply_exception_converges_to_failed_without_dying(tmp_path, app):
    def exploding_apply(release):
        raise RuntimeError("boom in swap")

    store = SettingsStore(tmp_path / "settings.json")
    svc = UpdateService(
        tmp_path,
        store,
        check_fn=Recorder(CHECK_OK),
        apply_fn=exploding_apply,
        is_frozen=True,
        clock=lambda: 1_000_000.0,
    )
    svc._run_check(auto=True)
    svc._run_apply()
    assert svc.state == "failed"
    assert "boom in swap" in svc.last_text


def test_threaded_apply_exception_never_sticks_downloading(tmp_path, app):
    def exploding_apply(release):
        raise OSError("file locked")

    store = SettingsStore(tmp_path / "settings.json")
    svc = UpdateService(
        tmp_path,
        store,
        check_fn=Recorder(CHECK_OK),
        apply_fn=exploding_apply,
        is_frozen=True,
        clock=lambda: 1_000_000.0,
    )
    svc._run_check(auto=True)
    svc.start_update()
    assert pump(app, lambda: svc.state == "failed"), f"stuck at {svc.state!r}"
    assert "file locked" in svc.last_text


def test_check_exception_converges(tmp_path, app):
    def exploding_check():
        raise ConnectionError("dns down")

    store = SettingsStore(tmp_path / "settings.json")
    svc = UpdateService(
        tmp_path,
        store,
        check_fn=exploding_check,
        apply_fn=Recorder((True, None)),
        is_frozen=True,
        clock=lambda: 1_000_000.0,
    )
    svc._run_check(auto=False)
    assert svc.state == "failed" and "dns down" in svc.last_text
    svc._run_check(auto=True)
    assert svc.state == "idle"


def test_applying_state_blocks_concurrent_triggers(tmp_path, app):
    svc, check, apply, _ = make_service(tmp_path)
    svc.state = "applying"
    svc.manual_check()
    svc.start_update()
    assert check.calls == [] and apply.calls == []


def test_auto_mode_emits_restart_after_ready(tmp_path, app):
    svc, _check, apply, store = make_service(tmp_path)
    store.save({"update_mode": "auto"}, debounce_ms=0)
    seen = []
    svc.restart_requested.connect(lambda: seen.append(1))
    svc._run_check(auto=True)
    assert pump(app, lambda: seen == [1] and svc.state == "ready")
    assert len(apply.calls) == 1


def test_notify_mode_never_auto_restarts(tmp_path, app):
    svc, _check, apply, store = make_service(tmp_path)
    store.save({"update_mode": "notify"}, debounce_ms=0)
    seen = []
    svc.restart_requested.connect(lambda: seen.append(1))
    svc._run_check(auto=True)
    svc.start_update()
    assert pump(app, lambda: svc.state == "ready")
    assert len(apply.calls) == 1
    assert seen == []


def test_request_restart_only_when_frozen(tmp_path, app):
    svc, _check, _apply, _store = make_service(tmp_path, is_frozen=False)
    seen = []
    svc.restart_requested.connect(lambda: seen.append(1))
    svc.request_restart()
    assert seen == [], "dev build must stay inert"
    svc.is_frozen = True
    svc.request_restart()
    assert seen == [1]
