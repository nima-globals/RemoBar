import os
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import Qt, QSettings
from PyQt6.QtWidgets import QApplication, QDialogButtonBox, QMessageBox
from PyQt6.QtTest import QTest
from src.spotlight_search import GroupedResults
from src.ui.spotlight_settings import SpotlightSettings
from src.ui.universal_spotlight import UniversalSpotlightWindow
from src.spotlight_app import apply_theme


class SpotlightUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.prefs = QSettings(tmp.name + "/settings.ini", QSettings.Format.IniFormat)
        self.engine = Mock()
        self.engine.search.return_value = GroupedResults("")
        self.window = UniversalSpotlightWindow(self.engine)
        self.write = Mock()
        self.dialog = SpotlightSettings(self.prefs, ["alt+space", "ctrl+alt+s"],
                                        Mock(return_value=False), self.write, Mock())
        self.window.settings_button.clicked.connect(lambda: self.dialog.present(self.window))
        self.dialog.accepted.connect(lambda: apply_theme(self.window, self.dialog.theme.currentText()))
        self.window.show_spotlight()
        self.app.processEvents()

    def tearDown(self):
        self.dialog.close()
        self.window.hide_spotlight()
        self.window._pool.waitForDone()
        self.app.processEvents()

    def open_settings(self):
        QTest.mouseClick(self.window.settings_button, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertTrue(self.dialog.isVisible())
        self.assertFalse(self.window.isVisible())

    def save(self):
        self.dialog.buttons.button(QDialogButtonBox.StandardButton.Save).click()

    def test_open_cancel_reopen_save(self):
        self.open_settings()
        self.dialog.theme.setCurrentText("Violet")
        QTest.keyClick(self.dialog, Qt.Key.Key_Escape)
        self.assertFalse(self.dialog.isVisible())
        self.window.show_spotlight()
        self.open_settings()
        self.assertEqual(self.dialog.theme.currentText(), "Ocean")
        self.dialog.theme.setCurrentText("Violet")
        self.dialog.delay.setValue(150)
        self.dialog.shortcut.setCurrentIndex(1)
        self.dialog.present(self.window)
        self.save()
        self.assertFalse(self.dialog.isVisible())
        self.assertEqual(self.prefs.value("delay", type=int), 150)
        self.assertEqual(self.prefs.value("shortcut"), "ctrl+alt+s")
        self.assertIn("36, 27, 56", self.window.card.styleSheet())
        self.write.assert_not_called()

    def test_registry_unavailable(self):
        self.dialog.read_startup.side_effect = PermissionError()
        self.open_settings()
        self.assertFalse(self.dialog.startup.isEnabled())
        self.save()
        self.write.assert_not_called()

    def test_startup_failure_allows_retry(self):
        self.open_settings()
        self.dialog.startup.click()
        self.write.side_effect = PermissionError()
        with patch.object(QMessageBox, "warning") as warning:
            self.save()
            warning.assert_called_once()
        self.assertTrue(self.dialog.isVisible())
        self.write.side_effect = None
        self.save()
        self.assertFalse(self.dialog.isVisible())

    def test_typing_invalidates_old_selection(self):
        self.window.results_list.addItem("old")
        self.window.results_list.setCurrentRow(0)
        seq = self.window._search_seq
        self.window.input_box.setText("new")
        self.window._on_search_finished(seq, GroupedResults("old"))
        self.assertIsNone(self.window.results_list.currentItem())
        self.assertIsNone(self.window._last_results)
        QTest.keyClick(self.window.input_box, Qt.Key.Key_Escape)
        self.assertFalse(self.window._debounce.isActive())
