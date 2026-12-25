"""Single-instance guard for the reader.

Two copies sharing one data directory race on ``reading_state.json`` (and the
per-book progress): a hidden older copy keeps auto-saving its own geometry and
scroll position over the newer window's values. The first launch owns a lock
file and a local server; later launches send an activation request and exit.
"""

import hashlib
import os
import signal
import sys
import time
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QCoreApplication, QLockFile, QObject, QSysInfo, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


LOCK_FILENAME = ".assassin.instance.lock"
ACTIVATE_MESSAGE = b"show\n"
ACTIVATE_ACK = b"shown\n"
CONNECT_TIMEOUT_MS = 150


def _allow_set_foreground(pid: Optional[int]) -> None:
    """Let a healthy primary take the foreground (Windows)."""
    if sys.platform != "win32" or pid is None:
        return
    try:
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(int(pid))
    except Exception:
        pass


class SingleInstance(QObject):
    """Owns the per-data-directory lock and wakes the existing window."""

    activation_requested = Signal()

    def __init__(self, data_dir: Path) -> None:
        super().__init__()
        self._data_dir = Path(data_dir)
        self._lock = QLockFile(str(self._data_dir / LOCK_FILENAME))
        self._server: Optional[QLocalServer] = None
        self._owned = False

    def _server_name(self) -> str:
        digest = hashlib.sha1(
            str(self._data_dir.resolve()).encode("utf-8")
        ).hexdigest()[:16]
        return f"assassin-reader-{digest}"

    def try_acquire(self) -> bool:
        """Become the primary instance; return False if another one owns it."""
        if self._owned:
            return True
        if not self._lock.tryLock(200):
            return False

        name = self._server_name()
        # Holding the lock means no live primary should own the socket; clear
        # a leftover endpoint from a crashed process before listening.
        QLocalServer.removeServer(name)
        server = QLocalServer(self)
        if not server.listen(name):
            QLocalServer.removeServer(name)
            server = QLocalServer(self)
            if not server.listen(name):
                server = None
        if server is not None:
            server.newConnection.connect(self._on_new_connection)
        self._server = server
        self._owned = True
        return True

    def owner_pid(self) -> Optional[int]:
        """PID of the running primary owning the lock, if verifiable."""
        try:
            info = self._lock.getLockInfo()
        except Exception:
            return None
        if not info or not isinstance(info, (tuple, list)) or len(info) < 2:
            return None
        try:
            pid, hostname = info[0], info[1]
            if str(hostname) != QSysInfo.machineHostName():
                return None
            return int(pid)
        except (TypeError, ValueError):
            return None

    def notify_existing(self, timeout_ms: int = 3000) -> bool:
        """Ask the running primary to show its window and wait for its ACK.

        A successful socket connect only proves the OS queued the connection.
        If the old process's main thread is stuck it never handles the request,
        so only the explicit ACK counts as success.
        """
        _allow_set_foreground(self.owner_pid())
        name = self._server_name()
        deadline = time.monotonic() + max(0, int(timeout_ms)) / 1000.0
        while True:
            socket = QLocalSocket()
            socket.connectToServer(name)
            if socket.waitForConnected(CONNECT_TIMEOUT_MS):
                socket.write(ACTIVATE_MESSAGE)
                socket.flush()
                received = bytearray()
                while time.monotonic() < deadline:
                    if socket.bytesAvailable() > 0:
                        received.extend(bytes(socket.readAll()))
                        if ACTIVATE_ACK in received:
                            socket.disconnectFromServer()
                            return True
                    QCoreApplication.processEvents()
                    if (
                        socket.state()
                        == QLocalSocket.LocalSocketState.UnconnectedState
                    ):
                        break
                    time.sleep(0.01)
                socket.abort()
                return False
            socket.abort()
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.05)

    def terminate_owner(self) -> bool:
        """Force-kill the verified primary (only after user confirmation)."""
        pid = self.owner_pid()
        if pid is None or pid == os.getpid():
            return False
        try:
            os.kill(pid, signal.SIGTERM)
        except (OSError, ValueError):
            return False
        return True

    def wait_until_acquired(self, timeout_ms: int = 3000) -> bool:
        """Retry taking the slot after terminating a hung primary."""
        deadline = time.monotonic() + max(0, int(timeout_ms)) / 1000.0
        while True:
            if self.try_acquire():
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.05)

    def release(self) -> None:
        """Drop the lock/server; used on quit and before an update relaunch."""
        if self._server is not None:
            name = self._server_name()
            self._server.close()
            QLocalServer.removeServer(name)
            self._server = None
        if self._owned:
            self._lock.unlock()
            self._owned = False

    def _on_new_connection(self) -> None:
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            if socket is None:
                continue
            socket.readAll()
            socket.disconnected.connect(socket.deleteLater)
            # Emit first: the ACK must only be sent once this process's main
            # thread has actually handled the activation request.
            self.activation_requested.emit()
            socket.write(ACTIVATE_ACK)
            socket.flush()
