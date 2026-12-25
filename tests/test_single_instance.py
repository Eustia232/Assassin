"""Single-instance guard: one app per data dir, later launches wake the first."""

import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QCoreApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from src.single_instance import LOCK_FILENAME, SingleInstance  # noqa: E402


def _app():
    return QApplication.instance() or QApplication([])


def _pump_until(predicate, timeout_s=2.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return bool(predicate())


def test_second_instance_is_rejected_and_wakes_first(tmp_path: Path):
    _app()
    primary = SingleInstance(tmp_path)
    assert primary.try_acquire() is True
    seen = []
    primary.activation_requested.connect(lambda: seen.append(1))
    try:
        second = SingleInstance(tmp_path)
        assert second.try_acquire() is False
        assert second.notify_existing(timeout_ms=1500) is True
        assert _pump_until(lambda: bool(seen)), "activation request was not delivered"
    finally:
        primary.release()

    # Releasing the slot lets a later launch (e.g. update restart) own it.
    third = SingleInstance(tmp_path)
    assert third.try_acquire() is True
    third.release()


def test_lock_is_per_data_dir(tmp_path: Path):
    _app()
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first = SingleInstance(tmp_path / "a")
    second = SingleInstance(tmp_path / "b")
    assert first.try_acquire() is True
    try:
        assert second.try_acquire() is True
    finally:
        second.release()
        first.release()


def test_stale_lock_from_dead_process_is_taken_over(tmp_path: Path):
    _app()
    lock_path = tmp_path / LOCK_FILENAME
    code = (
        "from PySide6.QtCore import QLockFile; "
        "import os; "
        f"lock = QLockFile({str(lock_path)!r}); "
        "assert lock.tryLock(0); "
        "os._exit(0)"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
    assert lock_path.exists(), "dead process should have left a stale lock"

    guard = SingleInstance(tmp_path)
    try:
        assert guard.try_acquire() is True
    finally:
        guard.release()


def _start_hung_primary(tmp_path: Path) -> subprocess.Popen:
    code = r"""
import sys, time
from pathlib import Path
from PySide6.QtWidgets import QApplication
from src.single_instance import SingleInstance

app = QApplication([])
guard = SingleInstance(Path(sys.argv[1]))
assert guard.try_acquire()
print("READY", flush=True)
time.sleep(30)
"""
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    line = process.stdout.readline().strip()
    if line != "READY":
        error = process.stderr.read() if process.poll() is not None else ""
        process.kill()
        process.wait()
        pytest.fail(f"hung primary failed to start: {line!r} {error}")
    return process


def test_unresponsive_owner_is_detected_then_terminated_and_replaced(tmp_path: Path):
    _app()
    child = _start_hung_primary(tmp_path)
    try:
        guard = SingleInstance(tmp_path)
        assert guard.try_acquire() is False
        # A successful socket connect is not an acknowledgement: the hung
        # primary never processes the activation request.
        assert guard.notify_existing(timeout_ms=350) is False
        assert guard.owner_pid() == child.pid
        assert guard.terminate_owner() is True
        assert guard.wait_until_acquired(timeout_ms=3000) is True
        guard.release()
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=5)


class _Signal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)


def test_run_app_secondary_wakes_primary_and_exits(monkeypatch, tmp_path: Path):
    import src.ui.main_window as mw_mod

    events = []

    class FakeGuard:
        def __init__(self, data_dir):
            self.data_dir = data_dir
            self.activation_requested = _Signal()

        def try_acquire(self):
            events.append("acquire")
            return False

        def notify_existing(self):
            events.append("notify")
            return True

    class FakeApp:
        aboutToQuit = _Signal()

        def exec(self):
            events.append("exec")
            return 0

    class FakeQApplication:
        @staticmethod
        def instance():
            return FakeApp()

    def fail_window(*args, **kwargs):
        events.append("window")
        raise AssertionError("secondary launch must not create a window")

    monkeypatch.setattr(mw_mod, "SingleInstance", FakeGuard)
    monkeypatch.setattr(mw_mod, "QApplication", FakeQApplication)
    monkeypatch.setattr(mw_mod, "MainWindow", fail_window)
    monkeypatch.setattr(mw_mod, "get_app_dir", lambda: tmp_path)

    assert mw_mod.run_app() == 0
    assert events == ["acquire", "notify"]


def test_run_app_primary_wires_activation_and_releases(monkeypatch, tmp_path: Path):
    import src.ui.main_window as mw_mod

    events = []
    seen = {}

    class FakeGuard:
        def __init__(self, data_dir):
            self.activation_requested = _Signal()
            seen["guard"] = self

        def try_acquire(self):
            events.append("acquire")
            return True

        def release(self):
            events.append("release")

        def notify_existing(self):
            events.append("notify")
            return True

    class FakeApp:
        def __init__(self):
            self.aboutToQuit = _Signal()

        def exec(self):
            events.append("exec")
            return 0

    fake_app = FakeApp()

    class FakeQApplication:
        @staticmethod
        def instance():
            return fake_app

    class FakeWindow:
        def __init__(self, single_instance=None):
            self.single_instance = single_instance
            seen["window"] = self
            events.append("window")

        def show(self):
            events.append("show")

        def activate_from_secondary(self):
            events.append("activate")

    monkeypatch.setattr(mw_mod, "SingleInstance", FakeGuard)
    monkeypatch.setattr(mw_mod, "QApplication", FakeQApplication)
    monkeypatch.setattr(mw_mod, "MainWindow", FakeWindow)
    monkeypatch.setattr(mw_mod, "get_app_dir", lambda: tmp_path)

    assert mw_mod.run_app() == 0
    assert events == ["acquire", "window", "show", "exec", "release"]
    assert seen["window"].single_instance is seen["guard"]
    # The guard's activation signal must be wired to the window.
    assert seen["guard"].activation_requested.slots == [
        seen["window"].activate_from_secondary
    ]


def test_run_app_replaces_unresponsive_instance_after_confirmation(
    monkeypatch, tmp_path: Path
):
    import src.ui.main_window as mw_mod

    events = []

    class FakeGuard:
        def __init__(self, data_dir):
            self.activation_requested = _Signal()

        def try_acquire(self):
            events.append("acquire")
            return False

        def notify_existing(self):
            events.append("notify")
            return False

        def terminate_owner(self):
            events.append("terminate")
            return True

        def wait_until_acquired(self, timeout_ms=3000):
            events.append("wait")
            return True

        def release(self):
            events.append("release")

    class FakeApp:
        def __init__(self):
            self.aboutToQuit = _Signal()

        def exec(self):
            events.append("exec")
            return 0

    class FakeQApplication:
        @staticmethod
        def instance():
            return FakeApp()

    class FakeWindow:
        def __init__(self, single_instance=None):
            events.append("window")

        def show(self):
            events.append("show")

        def activate_from_secondary(self):
            events.append("activate")

    def fake_confirm(instance):
        events.append("confirm")
        return True

    monkeypatch.setattr(mw_mod, "SingleInstance", FakeGuard)
    monkeypatch.setattr(mw_mod, "QApplication", FakeQApplication)
    monkeypatch.setattr(mw_mod, "MainWindow", FakeWindow)
    monkeypatch.setattr(mw_mod, "get_app_dir", lambda: tmp_path)
    monkeypatch.setattr(mw_mod, "_confirm_replace_hung_instance", fake_confirm)

    assert mw_mod.run_app() == 0
    assert events == [
        "acquire",
        "notify",
        "acquire",
        "confirm",
        "terminate",
        "wait",
        "window",
        "show",
        "exec",
        "release",
    ]


def test_run_app_can_cancel_replacing_unresponsive_instance(
    monkeypatch, tmp_path: Path
):
    import src.ui.main_window as mw_mod

    events = []

    class FakeGuard:
        def __init__(self, data_dir):
            self.activation_requested = _Signal()

        def try_acquire(self):
            events.append("acquire")
            return False

        def notify_existing(self):
            events.append("notify")
            return False

        def terminate_owner(self):
            events.append("terminate")
            return True

    def fake_confirm(instance):
        events.append("confirm")
        return False

    monkeypatch.setattr(mw_mod, "SingleInstance", FakeGuard)
    monkeypatch.setattr(mw_mod, "MainWindow", lambda **kw: events.append("window"))
    monkeypatch.setattr(mw_mod, "get_app_dir", lambda: tmp_path)
    monkeypatch.setattr(mw_mod, "_confirm_replace_hung_instance", fake_confirm)

    assert mw_mod.run_app() == 0
    assert events == ["acquire", "notify", "acquire", "confirm"]
