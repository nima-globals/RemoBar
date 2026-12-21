"""Standalone Windows search process and per-user Qt IPC."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from PyQt6.QtCore import QSharedMemory, QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QDialog, QFormLayout, QComboBox, QSpinBox, QDialogButtonBox
from .hotkey import HotkeyManager

ROOT = Path(__file__).resolve().parents[1]
PREFIX = f"LumaBar-{os.environ.get('USERNAME')}-v2-"


def listen(app, channel, callback):
    server = QLocalServer(app)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)

    def accept():
        socket = server.nextPendingConnection()
        socket.setReadBufferSize(256)

        def receive():
            if socket.canReadLine():
                data = bytes(socket.readLine()).decode("utf8", "ignore").strip()
                socket.disconnectFromServer()
                callback(data)

        socket.readyRead.connect(receive)
        socket.disconnected.connect(socket.deleteLater)
        QTimer.singleShot(2000, socket.abort)
        receive()

    server.newConnection.connect(accept)
    return server.listen(PREFIX + channel)


def send(channel, message):
    socket = QLocalSocket()
    socket.connectToServer(PREFIX + channel)
    if not socket.waitForConnected(200):
        return False
    socket.write((message + "\n").encode())
    socket.flush()
    return not socket.bytesToWrite() or socket.waitForBytesWritten(300)


def _acquire_or_forward(lock, show, timeout=10.0):
    """Wait for a starting or exiting instance before forwarding or taking over."""
    deadline = time.monotonic() + timeout
    while True:
        if lock.create(1):
            return True
        if send("search", "show" if show else "ping"):
            return False
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.2)


def run_spotlight():
    from .spotlight_search import SearchEngine
    from .ui.universal_spotlight import UniversalSpotlightWindow

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LumaBar.Spotlight")
    app = QApplication(sys.argv)
    app.setApplicationName("LumaBar")
    app.setQuitOnLastWindowClosed(False)
    lock = QSharedMemory(PREFIX + "lock")
    if not _acquire_or_forward(lock, "--background" not in sys.argv):
        return 0
    engine = SearchEngine(start_background=True)
    app.setWindowIcon(QIcon(str(ROOT / "assets" / "lumabar.ico")))
    window = UniversalSpotlightWindow(engine)
    tray = QSystemTrayIcon(app.windowIcon())
    menu = QMenu()
    menu.addAction("نمایش جستجو", window.show_spotlight)
    pause = menu.addAction("توقف موقت میانبر")
    pause.setCheckable(True)
    menu.addAction("به‌روزرسانی فهرست", lambda: threading.Thread(
        target=engine.refresh_index_once, daemon=True).start())
    menu.addAction("پاک کردن فهرست و سابقه", window._confirm_wipe)
    menu.addSeparator()
    menu.addAction("خروج از LumaBar", app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason: window.toggle_spotlight()
                           if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.setToolTip("LumaBar")
    tray.show()

    listen(app, "search", lambda msg: window.show_spotlight() if msg == "show" else None)
    prefs = QSettings("LumaBar", "LumaBar")
    shortcuts = ["alt+space", "ctrl+alt+space", "ctrl+alt+s", "ctrl+shift+space"]
    key = None

    def apply():
        nonlocal key
        window._debounce.setInterval(max(30, min(500, prefs.value("delay", 85, type=int))))
        if key:
            key.stop()
        key = HotkeyManager(prefs.value("shortcut", shortcuts[0]), fallbacks=shortcuts)
        key.activated.connect(window.toggle_spotlight)
        key.chosen.connect(lambda spec: tray.setToolTip("LumaBar • " + spec))
        key.registered.connect(lambda ok: None if ok else tray.showMessage("LumaBar", "Shortcut unavailable"))
        if not pause.isChecked():
            key.start()

    def settings():
        window.editing = True
        dialog = QDialog()
        dialog.setWindowTitle("LumaBar · Settings")
        form = QFormLayout(dialog)
        shortcut = QComboBox()
        shortcut.addItems(shortcuts)
        shortcut.setCurrentText(prefs.value("shortcut", shortcuts[0]))
        form.addRow("Shortcut", shortcut)
        delay = QSpinBox()
        delay.setRange(30, 500)
        delay.setSuffix(" ms")
        delay.setValue(window._debounce.interval())
        form.addRow("Typing delay", delay)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            prefs.setValue("delay", delay.value())
            prefs.setValue("shortcut", shortcut.currentText())
            apply()
        window.editing = False

    window.settings_button.clicked.connect(settings)
    menu.insertAction(pause, menu.addAction("Settings", settings))
    pause.toggled.connect(lambda checked: key.stop() if checked else key.start())
    apply()
    app.aboutToQuit.connect(lambda: key.stop())
    app.aboutToQuit.connect(lambda: window._pool.waitForDone())
    app.aboutToQuit.connect(engine.stop)
    app.aboutToQuit.connect(tray.hide)
    if "--background" not in sys.argv:
        window.show_spotlight()
    return app.exec()


if __name__ == "__main__":
    sys.exit(run_spotlight())
