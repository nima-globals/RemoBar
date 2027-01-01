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

    def test_local_favicon_and_native_icons(self):
        import sqlite3
        from pathlib import Path
        from PyQt6.QtGui import QImage
        from src.ui.lazy_icons import BrowserHistoryAdapters, load_icon
        for key in (("type", ".png"), ("folder", ""), ("path", os.path.join(os.environ["WINDIR"], "notepad.exe"))):
            self.assertFalse(load_icon(key).isNull())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = QImage(32, 32, QImage.Format.Format_RGB32)
            image.fill(Qt.GlobalColor.blue)
            self.assertTrue(image.save(str(root / "icon.png")))
            conn = sqlite3.connect(root / "Favicons")
            try:
                conn.executescript("""
                    CREATE TABLE icon_mapping(page_url TEXT, icon_id INTEGER);
                    CREATE TABLE favicon_bitmaps(icon_id INTEGER, width INTEGER, image_data BLOB);
                    INSERT INTO icon_mapping VALUES ('https://www.example.org/path', 1);
                """)
                conn.execute("INSERT INTO favicon_bitmaps VALUES (1,32,?)", ((root / "icon.png").read_bytes(),))
                conn.commit()
            finally:
                conn.close()
            with patch.object(BrowserHistoryAdapters, "_chromium_history_paths",
                              return_value=[("Chrome", root / "History")]):
                self.assertFalse(load_icon(("site", "example.org", "Chrome")).isNull())
                self.assertTrue(load_icon(("site", "missing.example", "Chrome")).isNull())

    def test_lazy_icons_visible_cached_and_cancelled(self):
        from src.spotlight_search import IndexItem, ItemType, SearchResult
        from PyQt6.QtGui import QImage
        w = self.window
        w._pool.waitForDone()
        self.app.processEvents()
        rows = [SearchResult(IndexItem(str(i), ItemType.APP, str(i), "", f"C:/{i}.exe"), 1)
                for i in range(30)]
        group = GroupedResults("apps", apps=rows, total_apps=len(rows))
        lazy = w.lazy_icons
        image = QImage(32, 32, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.red)
        with patch("src.ui.lazy_icons.load_icon", return_value=image) as load:
            w._render_results(group)
            load.assert_not_called()
            self.app.processEvents()
            lazy.timer.stop()
            lazy._visible()
            lazy.pool.waitForDone()
            self.app.processEvents()
            first = w.results_list.itemWidget(w.results_list.item(1))
            self.assertEqual(first.icon_label.pixmap().toImage().pixelColor(5, 5).name(), "#ff0000")
            self.assertGreater(load.call_count, 0)
            self.assertLess(load.call_count, len(rows))
            load.reset_mock()
            lazy.schedule()
            lazy.timer.stop()
            lazy._visible()
            lazy.pool.waitForDone()
            load.assert_not_called()
            token = lazy.cancel
            w.hide_spotlight()
            lazy._apply(token, ("path", "stale"), image)
            self.assertNotIn(("path", "stale"), lazy.cache)

    def test_fast_enter_and_file_selection(self):
        from src.spotlight_search.engine import search_actions
        for text, down in [("zzrandom", False), ("تهران", True), ("g: C++", False)]:
            self.window.show_spotlight()
            self.engine.search.return_value = GroupedResults(text, actions=search_actions(text))
            box = self.window.input_box
            box.setText(text)
            if down:
                self.window._debounce.stop()
                self.window._run_search()
                self.window._pool.waitForDone()
                self.app.processEvents()
                QTest.keyClick(box, Qt.Key.Key_Down)
            QTest.keyClick(box, Qt.Key.Key_Return)
            self.window._pool.waitForDone()
            self.app.processEvents()
            self.engine.launch_item.assert_called_once()
            item = self.engine.launch_item.call_args.args[0]
            self.assertEqual(item.item_id, "action:files" if down else "action:google")
            self.engine.launch_item.reset_mock()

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
