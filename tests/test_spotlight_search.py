"""Comprehensive test suite for Universal Spotlight Search."""
from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.hotkey import parse_hotkey
from src.spotlight_search.app_indexer import AppIndexer
from src.spotlight_search.browser_adapters import (
    BrowserHistoryAdapters,
    _extract_domain,
    _prtime_to_unix,
    _safe_copy_and_query,
    _webkit_to_unix,
)
from src.spotlight_search.engine import SearchEngine, direct_item_for_query
from src.spotlight_search.file_indexer import FileIndexer
from src.spotlight_search.models import IndexItem, ItemType
from src.spotlight_search.storage import EncryptedStorage


class TestSpotlightSearch(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="spot_test_"))

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_replace_reload_and_stable_top_results(self):
        engine = SearchEngine(data_dir=self.tmp_dir, start_background=False)
        try:
            store = engine.storage
            store.upsert_items(IndexItem(str(i), ItemType.FILE, "original", "Docs", str(i))
                               for i in range(32))
            store.upsert_items([IndexItem("3", ItemType.FILE, "changed", "Docs", "3")])
            self.assertEqual(len(store.fts_search("original")), 31)
            results = engine.search("original")
            self.assertEqual(results.total_files, 31)
            self.assertEqual([r.item.item_id for r in results.files], ["0", "1", "2", "4", "5", "6"])
        finally:
            engine.stop()
        store = EncryptedStorage(self.tmp_dir)
        try:
            self.assertEqual(store.fts_search("changed")[0][0].item_id, "3")
            self.assertEqual(len(store.fts_search("original")), 31)
        finally:
            store.close()

    def test_cancelled_fuzzy_search_does_not_cache_partial_results(self):
        engine = SearchEngine(data_dir=self.tmp_dir, start_background=False)
        try:
            engine.storage.upsert_items([
                IndexItem(str(i), ItemType.FILE, f"report{i}", "Docs", str(i))
                for i in range(200)
            ])
            checks = iter([False, True])
            aborted = engine.search("rpt", cancelled=lambda: next(checks, True))
            self.assertFalse(aborted.files)
            complete = engine.search("rpt")
            self.assertFalse(complete.from_cache)
            self.assertEqual(complete.total_files, 200)
        finally:
            engine.stop()

    def test_search_actions(self):
        from unittest.mock import patch
        engine = SearchEngine(data_dir=self.tmp_dir, start_background=False)
        self.addCleanup(engine.stop)
        actions = engine.search("C++ & فارسی").actions
        self.assertEqual([r.item.item_id for r in actions], ["action:google", "action:files"])
        self.assertIn("C%2B%2B%20%26%20", actions[0].item.target)
        with patch("os.startfile") as start:
            self.assertTrue(engine.launch_item(actions[1].item))
            start.assert_called_once_with(actions[1].item.target)
        self.assertEqual(engine.search("G: ABC").actions[0].item.target.split("=")[1], "ABC")
        self.assertEqual(engine.search("f:report").actions[0].item.item_id, "action:files")
        self.assertFalse(engine.search(r"G:\missing\path").actions)
        self.assertFalse(engine.search("").actions)
        self.assertEqual(engine.search("g:" + str(self.tmp_dir)).direct.item.item_type, ItemType.FILE)
        engine.storage.upsert_items([IndexItem("app:test", ItemType.APP, "Example", "", "test.exe")])
        self.assertFalse(engine.search("Example").actions)

    def test_provider_shortcuts_and_file_filters(self):
        engine = SearchEngine(data_dir=self.tmp_dir / "index", start_background=False)
        self.addCleanup(engine.stop)
        root = self.tmp_dir / "My Documents"
        other = self.tmp_dir / "My Documents Other"
        root.mkdir()
        other.mkdir()
        engine.storage.upsert_items([
            IndexItem("a", ItemType.FILE, "annual report.pdf", str(root), str(root / "annual report.pdf"), extra="pdf"),
            IndexItem("b", ItemType.FILE, "annual report.txt", str(root), str(root / "annual report.txt"), extra="txt"),
            IndexItem("c", ItemType.FILE, "annual report.pdf", str(other), str(other / "annual report.pdf"), extra="pdf"),
        ])
        results = engine.search(f'annual ext:PDF path:"{root}"')
        self.assertEqual([r.item.item_id for r in results.files], ["a"])
        self.assertEqual([r.item.item_id for r in engine.search("ext:txt").files], ["b"])
        self.assertIn("github.com/search?q=C%2B%2B%20%26%20", engine.search("gh: C++ & فارسی").actions[0].item.target)
        self.assertIn("youtube.com/results?search_query=", engine.search("yt: music").actions[0].item.target)

    def test_file_scan_discovers_nested_and_hidden_file_types(self):
        root = self.tmp_dir / "scan"
        nested = root / "one" / "two" / "three" / "four"
        nested.mkdir(parents=True)
        (nested / ".hidden.custom").write_text("hello")
        (nested / "settings.ini").write_text("hello")
        indexer = FileIndexer(extra_roots=[root], include_fixed_drives=False)
        indexer._default_roots = lambda: [(root, 64)]
        names = {item.title for item in indexer.iter_items()}
        self.assertIn(".hidden.custom", names)
        self.assertIn("settings.ini", names)

    def test_index_batches_are_searchable_before_scan_finishes(self):
        from unittest.mock import Mock
        engine = SearchEngine(data_dir=self.tmp_dir, start_background=False)
        self.addCleanup(engine.stop)
        engine.app_indexer.collect = Mock(return_value=[])
        engine.browser_adapters.collect = Mock(return_value=[])
        def discoveries(_stop):
            for i in range(250):
                yield IndexItem(f"file:{i}", ItemType.FILE, f"needle{i}.txt", "", f"C:/needle{i}.txt", extra="txt")
            self.assertTrue(engine.search("needle0").files)
            yield IndexItem("file:last", ItemType.FILE, "last.txt", "", "C:/last.txt", extra="txt")
        engine.file_indexer.iter_items = discoveries
        self.assertEqual(engine.refresh_index_once()["files"], 251)
        self.assertTrue(engine.search("last").files)

    def test_encryption_dpapi_and_wipe(self):
        secret_url = "https://secret-internal-portal.example.com/payroll"
        secret_title = "Confidential Payroll Sheet 2026"
        store = EncryptedStorage(data_dir=self.tmp_dir)
        store.upsert_items([
            IndexItem(
                item_id=f"web:{secret_url}",
                item_type=ItemType.WEB,
                title=secret_title,
                subtitle="secret-internal-portal.example.com",
                target=secret_url,
                domain="secret-internal-portal.example.com",
                visit_count=5,
                last_accessed=time.time(),
            )
        ])
        store.close()

        # Raw SQLite file must NOT contain plaintext title or URL
        raw_db = (self.tmp_dir / "spotlight_index.db").read_bytes()
        self.assertNotIn(b"Confidential Payroll", raw_db)
        self.assertNotIn(b"secret-internal-portal", raw_db)
        self.assertTrue((self.tmp_dir / "spotlight_key.dpapi").exists())

        # Reopen with DPAPI unwrap -> must decrypt cleanly
        store2 = EncryptedStorage(data_dir=self.tmp_dir)
        self.assertEqual(store2.item_count(), 1)
        hits = store2.fts_search('"Confidential"*')
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0][0].target, secret_url)

        # Wipe all data -> 0 items
        store2.wipe_all_data()
        self.assertEqual(store2.item_count(), 0)
        store2.close()

    def test_universal_search_ranking_and_learning(self):
        engine = SearchEngine(data_dir=self.tmp_dir, start_background=False)
        now = time.time()
        engine.storage.upsert_items([
            IndexItem(item_id="app:youtube", item_type=ItemType.APP, title="YouTube", subtitle="App", target="https://youtube.com"),
            IndexItem(item_id="web:yt1", item_type=ItemType.WEB, title="YouTube", subtitle="youtube.com", target="https://www.youtube.com/", domain="youtube.com", visit_count=40, last_accessed=now - 60),
            IndexItem(item_id="web:yt2", item_type=ItemType.WEB, title="YouTube Music - Chill Mix", subtitle="music.youtube.com", target="https://music.youtube.com/watch?v=1", domain="music.youtube.com", visit_count=10, last_accessed=now - 3600),
            IndexItem(item_id="file:yt", item_type=ItemType.FILE, title="youtube_ideas.md", subtitle=r"C:\Users\test\Documents", target=r"C:\Users\test\Documents\youtube_ideas.md", last_accessed=now - 120),
            IndexItem(item_id="web:irrelevant", item_type=ItemType.WEB, title="Random Blog", subtitle="blog.example.org", target="https://blog.example.org/", domain="blog.example.org", visit_count=9999, last_accessed=now),
        ])

        res = engine.search("YouTube")
        self.assertGreaterEqual(len(res.apps), 1)
        self.assertGreaterEqual(len(res.web), 2)
        self.assertGreaterEqual(len(res.files), 1)
        # Irrelevant high-frequency item must not appear
        all_titles = [r.item.title for r in (res.apps + res.web + res.files)]
        self.assertNotIn("Random Blog", all_titles)

        # Fuzzy query "ytb"
        fuzzy_res = engine.search("ytb")
        self.assertTrue(any("YouTube" in r.item.title for r in fuzzy_res.apps + fuzzy_res.web))

        # Cache hit on repeat query
        res_cached = engine.search("YouTube")
        self.assertTrue(res_cached.from_cache)

        # Behavioral learning boosts yt2 when selected for "youtube"
        engine.behavioral.record_launch("web:yt2", "youtube")
        engine.behavioral.record_launch("web:yt2", "youtube")
        engine.behavioral.record_launch("web:yt2", "youtube")
        engine.cache.invalidate_all()
        res_after = engine.search("youtube")
        self.assertEqual(res_after.web[0].item.item_id, "web:yt2")
        engine.stop()

    def test_dynamic_slot_allocation_no_empty_categories(self):
        engine = SearchEngine(data_dir=self.tmp_dir, start_background=False)
        items = [
            IndexItem(item_id=f"web:doc{i}", item_type=ItemType.WEB, title=f"Python Docs {i}", subtitle="docs.python.org", target=f"https://docs.python.org/{i}", domain="docs.python.org", visit_count=10 - i)
            for i in range(6)
        ]
        engine.storage.upsert_items(items)
        res = engine.search("python")
        self.assertEqual(len(res.apps), 0)
        self.assertEqual(len(res.files), 0)
        # Unused app+file slots dynamically expand web results up to 6
        self.assertEqual(len(res.web), 6)
        self.assertEqual(len(res.visible_categories()), 1)
        engine.stop()

    def test_direct_url_and_path_are_top_actions(self):
        web = direct_item_for_query("nimaebrahimi.ir")
        self.assertIsNotNone(web)
        self.assertEqual(web.item_type, ItemType.WEB)
        self.assertEqual(web.target, "https://nimaebrahimi.ir")

        folder = direct_item_for_query(str(self.tmp_dir))
        self.assertIsNotNone(folder)
        self.assertEqual(folder.item_type, ItemType.FILE)
        self.assertTrue(folder.is_dir)

        engine = SearchEngine(data_dir=self.tmp_dir / "index", start_background=False)
        result = engine.search("nimaebrahimi.ir")
        self.assertIsNotNone(result.direct)
        self.assertEqual(result.direct.item.target, "https://nimaebrahimi.ir")
        engine.stop()

    def test_browser_adapters_and_timestamps(self):
        self.assertEqual(_extract_domain("https://www.YouTube.com/watch?v=1"), "youtube.com")
        # WebKit: 2025-01-01T00:00:00Z -> 1735689600
        wk = int((1735689600 + 11644473600) * 1_000_000)
        self.assertAlmostEqual(_webkit_to_unix(wk), 1735689600.0, places=1)
        self.assertAlmostEqual(_prtime_to_unix(1735689600 * 1_000_000), 1735689600.0, places=1)

        # Synthetic Chromium SQLite test
        db_file = self.tmp_dir / "History"
        conn = sqlite3.connect(str(db_file))
        conn.execute("CREATE TABLE urls (url TEXT, title TEXT, visit_count INTEGER, last_visit_time INTEGER, hidden INTEGER)")
        conn.execute("INSERT INTO urls VALUES ('https://github.com/openai', 'OpenAI GitHub', 12, ?, 0)", (wk,))
        conn.commit()
        conn.close()

        rows = _safe_copy_and_query(db_file, "SELECT url, title, visit_count, last_visit_time FROM urls")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], "OpenAI GitHub")

    def test_real_windows_indexers_and_hotkey(self):
        mods, vk = parse_hotkey("alt+space")
        self.assertGreater(mods, 0)
        self.assertEqual(vk, 0x20)

        t0 = time.perf_counter()
        apps = AppIndexer().collect(include_uwp=False)
        files = FileIndexer(max_depth=1, max_items_per_run=100).collect()
        web = BrowserHistoryAdapters(max_per_profile=50).collect()
        elapsed = time.perf_counter() - t0
        self.assertGreater(len(apps), 5)
        self.assertLess(elapsed, 8.0)

    def test_qt_ui_offscreen(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PyQt6.QtWidgets import QApplication
        from src.ui.universal_spotlight import UniversalSpotlightWindow

        app = QApplication.instance() or QApplication(sys.argv)
        engine = SearchEngine(data_dir=self.tmp_dir, start_background=False)
        engine.storage.upsert_items([
            IndexItem(item_id="app:calc", item_type=ItemType.APP, title="Calculator", subtitle="calc.exe", target="calc.exe"),
        ])
        win = UniversalSpotlightWindow(engine)
        win.show_spotlight()
        win.input_box.setText("calc")
        win._run_search()
        app.processEvents()
        self.assertTrue(win.isVisible())
        win.hide_spotlight()
        self.assertFalse(win.isVisible())
        win._pool.waitForDone()
        win.close()
        engine.stop()


if __name__ == "__main__":
    unittest.main(verbosity=2)
