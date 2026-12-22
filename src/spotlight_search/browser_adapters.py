"""Privacy-first read-only Browser History Adapters (Chrome, Edge, Brave, Opera, Vivaldi, Firefox)."""
from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

from .models import IndexItem, ItemType

logger = logging.getLogger("remobar.spotlight.browser")

# Seconds between 1601-01-01 (Windows/WebKit epoch) and 1970-01-01 (Unix epoch)
_WEBKIT_EPOCH_DIFF_SEC = 11644473600.0


def _webkit_to_unix(webkit_us: int) -> float:
    if not webkit_us or webkit_us <= 0:
        return 0.0
    return max(0.0, (webkit_us / 1_000_000.0) - _WEBKIT_EPOCH_DIFF_SEC)


def _prtime_to_unix(pr_us: int) -> float:
    if not pr_us or pr_us <= 0:
        return 0.0
    return max(0.0, pr_us / 1_000_000.0)


def _extract_domain(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        return host.split(":")[0]
    except Exception:
        return ""


def _safe_copy_and_query(db_path: Path, sql: str, params: Tuple = ()) -> List[Tuple]:
    """Copy a potentially locked browser SQLite file to a temp file, query read-only, and delete temp."""
    if not db_path.is_file():
        return []
    tmp_path: Optional[str] = None
    try:
        fd, tmp_path = tempfile.mkstemp(prefix="spot_hist_", suffix=".sqlite")
        os.close(fd)
        shutil.copy2(str(db_path), tmp_path)
        conn = sqlite3.connect(f"file:{tmp_path}?mode=ro", uri=True)
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()
    except PermissionError:
        logger.debug("Browser DB access denied (skipping): %s", db_path)
        return []
    except Exception as exc:
        logger.debug("Browser DB read skipped (%s): %s", db_path, exc)
        return []
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


class BrowserHistoryAdapters:
    """Discovers and incrementally reads page titles, URLs, visit counts, and timestamps."""

    def __init__(self, max_per_profile: int = 450):
        self.max_per_profile = max_per_profile
        self._profile_mtimes: Dict[str, float] = {}

    def _chromium_history_paths(self) -> List[Tuple[str, Path]]:
        local_app = Path(os.environ.get("LOCALAPPDATA", ""))
        roaming_app = Path(os.environ.get("APPDATA", ""))
        roots = [
            ("Chrome", local_app / "Google" / "Chrome" / "User Data"),
            ("Edge", local_app / "Microsoft" / "Edge" / "User Data"),
            ("Brave", local_app / "BraveSoftware" / "Brave-Browser" / "User Data"),
            ("Vivaldi", local_app / "Vivaldi" / "User Data"),
            ("Opera", roaming_app / "Opera Software" / "Opera Stable"),
        ]
        found: List[Tuple[str, Path]] = []
        for browser_name, base in roots:
            if not base.is_dir():
                continue
            direct = base / "History"
            if direct.is_file():
                found.append((browser_name, direct))
                continue
            for sub in base.iterdir():
                if sub.is_dir() and (sub.name == "Default" or sub.name.startswith("Profile ")):
                    hist = sub / "History"
                    if hist.is_file():
                        found.append((browser_name, hist))
        return found

    def _firefox_history_paths(self) -> List[Tuple[str, Path]]:
        roaming_app = Path(os.environ.get("APPDATA", ""))
        ff_root = roaming_app / "Mozilla" / "Firefox" / "Profiles"
        found: List[Tuple[str, Path]] = []
        if not ff_root.is_dir():
            return found
        for prof in ff_root.iterdir():
            if prof.is_dir():
                places = prof / "places.sqlite"
                if places.is_file():
                    found.append(("Firefox", places))
        return found

    def collect(self) -> List[IndexItem]:
        merged: Dict[str, IndexItem] = {}

        # Chromium-based browsers
        for browser_name, hist_path in self._chromium_history_paths():
            key = str(hist_path)
            try:
                mtime = hist_path.stat().st_mtime
            except OSError:
                continue
            if self._profile_mtimes.get(key) == mtime:
                continue
            self._profile_mtimes[key] = mtime

            rows = _safe_copy_and_query(
                hist_path,
                """
                SELECT url, title, visit_count, last_visit_time
                FROM urls
                WHERE hidden = 0 AND visit_count > 0
                ORDER BY last_visit_time DESC
                LIMIT ?
                """,
                (self.max_per_profile,),
            )
            for url, title, visits, raw_ts in rows:
                self._merge_web_row(merged, url, title, visits, _webkit_to_unix(int(raw_ts or 0)), browser_name)

        # Firefox
        for browser_name, places_path in self._firefox_history_paths():
            key = str(places_path)
            try:
                mtime = places_path.stat().st_mtime
            except OSError:
                continue
            if self._profile_mtimes.get(key) == mtime:
                continue
            self._profile_mtimes[key] = mtime

            rows = _safe_copy_and_query(
                places_path,
                """
                SELECT url, title, visit_count, last_visit_date
                FROM moz_places
                WHERE hidden = 0 AND visit_count > 0 AND last_visit_date IS NOT NULL
                ORDER BY last_visit_date DESC
                LIMIT ?
                """,
                (self.max_per_profile,),
            )
            for url, title, visits, raw_ts in rows:
                self._merge_web_row(merged, url, title, visits, _prtime_to_unix(int(raw_ts or 0)), browser_name)

        return list(merged.values())

    def _merge_web_row(
        self,
        merged: Dict[str, IndexItem],
        url: Optional[str],
        title: Optional[str],
        visits: Optional[int],
        last_ts: float,
        browser_name: str,
    ) -> None:
        if not url:
            return
        url_s = url.strip()
        if not (url_s.startswith("http://") or url_s.startswith("https://")):
            return
        domain = _extract_domain(url_s)
        if not domain:
            return
        clean_title = (title or "").strip() or domain
        iid = f"web:{url_s}"
        visit_cnt = int(visits or 1)

        existing = merged.get(iid)
        if existing is not None:
            existing.visit_count = max(existing.visit_count, visit_cnt)
            existing.last_accessed = max(existing.last_accessed, last_ts)
            if len(clean_title) > len(existing.title):
                existing.title = clean_title
        else:
            merged[iid] = IndexItem(
                item_id=iid,
                item_type=ItemType.WEB,
                title=clean_title,
                subtitle=domain,
                target=url_s,
                domain=domain,
                visit_count=visit_cnt,
                last_accessed=last_ts,
                extra=browser_name,
            )
