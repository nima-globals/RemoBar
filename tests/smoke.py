import os
import sys
import traceback
sys.excepthook = lambda *args: traceback.print_exception(*args)
import tempfile
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import QEvent, QSettings, QTimer, Qt
from PyQt6.QtWidgets import QApplication, QSpinBox, QComboBox
from PyQt6.QtTest import QTest
from src import spotlight_app as main
from src.spotlight_search import storage

with tempfile.TemporaryDirectory() as folder:
    storage._DEFAULT_DATA_DIR = Path(folder)
    main.PREFIX = str(uuid4())
    prefs = QSettings(folder + "/prefs.ini", QSettings.Format.IniFormat)
    main.QSettings = lambda *args: prefs
    done = []

    def edit():
        dlg = next(w for w in QApplication.topLevelWidgets() if isinstance(w, main.SpotlightSettings))
        win = next(w for w in QApplication.topLevelWidgets() if hasattr(w, "settings_button"))
        assert dlg.isVisible()
        assert not win.isVisible()
        dlg.findChild(QSpinBox).setValue(135)
        dlg.findChild(QComboBox).setCurrentIndex(2)
        dlg.accept()

    def exercise():
        win = next(w for w in QApplication.topLevelWidgets() if hasattr(w, "settings_button"))
        win.show_spotlight()

        QTest.mouseClick(win.settings_button, Qt.MouseButton.LeftButton)
        QTest.qWait(50)
        edit()
        assert prefs.value("shortcut") == "ctrl+alt+s"
        assert win._debounce.interval() == 135
        assert not win.settings_button.icon().isNull()
        win.show_spotlight()
        QApplication.sendEvent(win, QEvent(QEvent.Type.WindowDeactivate))
        assert not win.isVisible(), "Window should hide when deactivated"
        win.show_spotlight()
        win.settings_button.setFocus()
        QTest.keyClick(win.settings_button, Qt.Key.Key_Escape)
        assert not win.isVisible(), "Escape should hide even when a button has focus"
        for i in range(100):
            win.input_box.setText(str(i))
        done.append(True)
        QTimer.singleShot(350, QApplication.quit)

    original = QApplication.exec
    def run():
        QTimer.singleShot(250, exercise)
        QTimer.singleShot(4500, QApplication.quit)
        return original()

    with patch.object(QApplication, "exec", staticmethod(run)):
        assert main.run_spotlight() == 0 and done
print("Settings and shutdown OK")
