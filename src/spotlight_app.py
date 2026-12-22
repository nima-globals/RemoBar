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
from PyQt6.QtWidgets import QDialog, QFormLayout, QComboBox, QSpinBox, QDialogButtonBox, QCheckBox, QPushButton, QMessageBox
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
    return f'"{sys.executable}" -m src.spotlight_app --background'


def startup_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            return bool(winreg.QueryValueEx(key, "RemoBar")[0])
    except FileNotFoundError:
        return False


def set_startup(enabled):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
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
    menu.addAction("نمایش جستجو", window.show_spotlight)
    pause = menu.addAction("توقف موقت میانبر")
    pause.setCheckable(True)
    menu.addAction("به‌روزرسانی فهرست", lambda: threading.Thread(
        target=engine.refresh_index_once, daemon=True).start())
    menu.addAction("پاک کردن فهرست و سابقه", window._confirm_wipe)
    menu.addSeparator()
    menu.addAction("خروج از RemoBar", app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason: window.toggle_spotlight()
                           if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.setToolTip("RemoBar")
    tray.show()

    listen(app, "search", lambda msg: window.show_spotlight() if msg == "show" else None)
    prefs = QSettings("RemoBar", "RemoBar")
    old_prefs = QSettings("LumaBar", "LumaBar")
    for name in ("delay", "shortcut"):
        if not prefs.contains(name) and old_prefs.contains(name):
            prefs.setValue(name, old_prefs.value(name))
    shortcuts = ["alt+space", "ctrl+alt+space", "ctrl+alt+s", "ctrl+shift+space"]
    key = None

    def apply():
        nonlocal key
        window._debounce.setInterval(max(30, min(500, prefs.value("delay", 85, type=int))))
        if key:
            key.stop()
        key = HotkeyManager(prefs.value("shortcut", shortcuts[0]), fallbacks=shortcuts)
        key.activated.connect(window.toggle_spotlight)
        key.chosen.connect(lambda spec: tray.setToolTip("RemoBar • " + spec))
        key.registered.connect(lambda ok: None if ok else tray.showMessage("RemoBar", "Shortcut unavailable"))
        if not pause.isChecked():
            key.start()

    def settings():
        window.editing = True
        dialog = QDialog()
        dialog.setWindowTitle("RemoBar · Settings")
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
        theme = QComboBox()
        theme.addItems(["Ocean", "Violet"])
        theme.setCurrentText(prefs.value("theme", "Ocean"))
        form.addRow("Theme", theme)
        startup = QCheckBox("Start RemoBar when I sign in")
        startup.setChecked(startup_enabled())
        form.addRow(startup)
        desktop = QPushButton("Create desktop shortcut")
        def make_shortcut():
            try:
                create_shortcut()
                QMessageBox.information(dialog, "RemoBar", "Desktop shortcut created.")
            except Exception as exc:
                QMessageBox.warning(dialog, "RemoBar", str(exc))
        desktop.clicked.connect(make_shortcut)
        form.addRow(desktop)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            try:
                set_startup(startup.isChecked())
            except OSError as exc:
                QMessageBox.warning(dialog, "RemoBar", str(exc))
                window.editing = False
                return
            prefs.setValue("theme", theme.currentText())
            apply_theme(window, theme.currentText())
            prefs.setValue("delay", delay.value())
            prefs.setValue("shortcut", shortcut.currentText())
            apply()
        window.editing = False

    window.settings_button.clicked.connect(settings)
    menu.insertAction(pause, menu.addAction("Settings", settings))
    pause.toggled.connect(lambda checked: key.stop() if checked else key.start())
    apply()
    apply_theme(window, prefs.value("theme", "Ocean"))
    app.aboutToQuit.connect(lambda: key.stop())
    app.aboutToQuit.connect(lambda: window._pool.waitForDone())
    app.aboutToQuit.connect(engine.stop)
    app.aboutToQuit.connect(tray.hide)
    if "--background" not in sys.argv:
        window.show_spotlight()
    return app.exec()


if __name__ == "__main__":
    sys.exit(run_spotlight())
