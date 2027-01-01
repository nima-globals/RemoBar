"""Standalone Windows search process and per-user Qt IPC."""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import winreg
import shutil

from PyQt6.QtCore import QSharedMemory, QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from PyQt6.QtCore import QSettings
from .ui.spotlight_settings import SpotlightSettings
from .hotkey import HotkeyManager

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
PREFIX = f"RemoBar-{os.environ.get('USERNAME')}-v2-"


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


def executable_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --background'
    python = Path(sys.executable).with_name("pythonw.exe")
    return f'"{python if python.exists() else sys.executable}" "{ROOT / "run_app.py"}" --background'


def startup_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            return winreg.QueryValueEx(key, "RemoBar")[0] == executable_command()
    except FileNotFoundError:
        return False


def set_startup(enabled):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                            0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, "RemoBar", 0, winreg.REG_SZ, executable_command())
        else:
            try:
                winreg.DeleteValue(key, "RemoBar")
            except FileNotFoundError:
                pass


def create_shortcut():
    import win32com.client
    from win32com.shell import shell, shellcon
    desktop = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0))
    shortcut = win32com.client.Dispatch("WScript.Shell").CreateShortCut(str(desktop / "RemoBar.lnk"))
    shortcut.TargetPath = sys.executable
    shortcut.Arguments = "" if getattr(sys, "frozen", False) else "-m src.spotlight_app"
    shortcut.WorkingDirectory = str(Path(sys.executable).parent if getattr(sys, "frozen", False) else ROOT)
    shortcut.IconLocation = sys.executable if getattr(sys, "frozen", False) else str(ROOT / "assets" / "remobar.ico")
    shortcut.Save()


def apply_theme(window, theme):
    from PyQt6.QtWidgets import QWidget
    for widget in [window] + window.findChildren(QWidget):
        if widget.property("originalStyle") is None:
            widget.setProperty("originalStyle", widget.styleSheet())
        style = widget.property("originalStyle") or ""
        if theme == "Violet":
            style = style.replace("15, 23, 42", "36, 27, 56").replace("56, 189, 248", "196, 164, 255")
            style = style.replace("#38bdf8", "#c4a4ff").replace("#0f172a", "#241b38").replace("#253145", "#453258")
        widget.setStyleSheet(style)


def run_spotlight():
    from .spotlight_search import SearchEngine
    from .ui.universal_spotlight import UniversalSpotlightWindow

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("RemoBar.Spotlight")
    app = QApplication(sys.argv)
    app.setApplicationName("RemoBar")
    app.setQuitOnLastWindowClosed(False)
    lock = QSharedMemory(PREFIX + "lock")
    if not _acquire_or_forward(lock, "--background" not in sys.argv):
        return 0
    data_root = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    old_data, new_data = data_root / "LumaBar" / "spotlight", data_root / "RemoBar" / "spotlight"
    if old_data.exists() and not new_data.exists():
        shutil.copytree(old_data, new_data)
    engine = SearchEngine(start_background=True)
    app.setWindowIcon(QIcon(str(ROOT / "assets" / "remobar.ico")))
    window = UniversalSpotlightWindow(engine)
    tray = QSystemTrayIcon(app.windowIcon())
    menu = QMenu()
    menu.addAction("نمایش جستجو", lambda: toggle(True))
    pause = menu.addAction("توقف موقت میانبر")
    pause.setCheckable(True)
    menu.addAction("به‌روزرسانی فهرست", lambda: threading.Thread(
        target=engine.refresh_index_once, daemon=True).start())
    menu.addAction("پاک کردن فهرست و سابقه", window._confirm_wipe)
    menu.addSeparator()
    menu.addAction("خروج از RemoBar", app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason: toggle()
                           if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.setToolTip("RemoBar")
    tray.show()

    listen(app, "search", lambda msg: toggle(True) if msg == "show" else None)
    prefs = QSettings("RemoBar", "RemoBar")
    old_prefs = QSettings("LumaBar", "LumaBar")
    for name in ("delay", "shortcut"):
        if not prefs.contains(name) and old_prefs.contains(name):
            prefs.setValue(name, old_prefs.value(name))
    shortcuts = ["alt+space", "ctrl+alt+space", "ctrl+alt+s", "ctrl+shift+space"]
    key = None

    def toggle(show=False):
        if dialog.isVisible():
            settings()
        elif show:
            window.show_spotlight()
        else:
            window.toggle_spotlight()

    def apply():
        nonlocal key
        window._debounce.setInterval(max(30, min(500, prefs.value("delay", 85, type=int))))
        if key:
            key.stop()
        key = HotkeyManager(prefs.value("shortcut", shortcuts[0]), fallbacks=shortcuts)
        key.activated.connect(toggle)
        key.chosen.connect(lambda spec: tray.setToolTip("RemoBar • " + spec))
        key.registered.connect(lambda ok: None if ok else tray.showMessage("RemoBar", "Shortcut unavailable"))
        if not pause.isChecked():
            key.start()

    dialog = SpotlightSettings(prefs, shortcuts, startup_enabled, set_startup, create_shortcut)

    def settings():
        dialog.present(window)

    dialog.accepted.connect(apply)
    dialog.accepted.connect(lambda: apply_theme(window, dialog.theme.currentText()))
    window.settings_button.clicked.connect(settings)
    menu.insertAction(pause, menu.addAction("Settings", settings))
    pause.toggled.connect(lambda checked: key.stop() if checked else key.start())
    apply()
    apply_theme(window, prefs.value("theme", "Ocean"))
    app.aboutToQuit.connect(lambda: key.stop())
    app.aboutToQuit.connect(lambda: window._pool.waitForDone())
    app.aboutToQuit.connect(window.lazy_icons.reset)
    app.aboutToQuit.connect(lambda: window.lazy_icons.pool.waitForDone())
    app.aboutToQuit.connect(engine.stop)
    app.aboutToQuit.connect(tray.hide)
    if "--background" not in sys.argv:
        window.show_spotlight()
    return app.exec()


if __name__ == "__main__":
    sys.exit(run_spotlight())
