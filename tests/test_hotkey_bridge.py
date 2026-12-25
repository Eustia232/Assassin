"""Global hotkey callbacks must be marshalled onto the GUI thread."""

import threading
import time

import pytest

pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QCoreApplication, QObject, Qt, QThread  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from src.ui.main_window import _HotkeyBridge  # noqa: E402


class _Receiver(QObject):
    def __init__(self):
        super().__init__()
        self.threads = []

    def on_activated(self):
        self.threads.append(QThread.currentThread())


def test_hotkey_bridge_delivers_on_gui_thread():
    app = QApplication.instance() or QApplication([])
    bridge = _HotkeyBridge()
    receiver = _Receiver()
    bridge.activated.connect(
        receiver.on_activated, Qt.ConnectionType.QueuedConnection
    )

    # The keyboard library invokes hotkey callbacks from its listener thread.
    worker = threading.Thread(target=bridge.activated.emit)
    worker.start()
    worker.join()

    deadline = time.monotonic() + 2.0
    while not receiver.threads and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)

    assert receiver.threads, "hotkey signal was not delivered"
    assert all(thread == app.thread() for thread in receiver.threads)
