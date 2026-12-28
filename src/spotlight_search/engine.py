"""Universal Spotlight Search Engine orchestrating indexing, caching, ranking, and launching."""
from __future__ import annotations

import gc
import logging
import ntpath
import os
import re
import subprocess
import threading
import time
import webbrowser
from pathlib import Path
from typing import Callable, Dict, List, Optional
from urllib.parse import quote, urlparse

from .app_indexer import AppIndexer
from .behavioral import BehavioralLearning
from .browser_adapters import BrowserHistoryAdapters
from .cache import CacheManager
from .file_indexer import FileIndexer
from .models import GroupedResults, IndexItem, ItemType, SearchResult
from .ranking import RankingEngine
from .storage import EncryptedStorage

logger = logging.getLogger("remobar.spotlight.engine")

_FTS_SAFE_RE = re.compile(r"[^\w]+", re.UNICODE)
_DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)(?:localhost|(?:\d{1,3}\.){3}\d{1,3}|"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63})"
    r"(?::\d{1,5})?(?:[/\?#].*)?$",
    re.IGNORECASE,
)


def _build_fts_query(query: str) -> str:
    tokens = [t for t in _FTS_SAFE_RE.split(query.strip()) if t]
    if not tokens:
        return ""
    # Prefix-match each token in FTS5
    return " ".join(f'"{t}"*' for t in tokens[:6])


def direct_item_for_query(query: str) -> Optional[IndexItem]:
    """Build the obvious open action for a URL/domain or existing Windows path."""
    raw = (query or "").strip().strip('"')
    if not raw:
        return None

    expanded = os.path.abspath(os.path.expandvars(os.path.expanduser(raw)))
    looks_like_path = bool(
        re.match(r"^[a-zA-Z]:[\\/]", raw)
        or raw.startswith(("\\\\", ".\\", "..\\", "./", "../"))
    )
    if (looks_like_path or os.path.exists(expanded)) and os.path.exists(expanded):
        is_dir = os.path.isdir(expanded)
        return IndexItem(
            item_id=f"direct:file:{expanded.casefold()}",
            item_type=ItemType.FILE,
            title=(f"Open folder: {expanded}" if is_dir else f"Open file: {os.path.basename(expanded)}"),
            subtitle=expanded,
            target=expanded,
            is_dir=is_dir,
            extra=("" if is_dir else Path(expanded).suffix.lstrip(".")),
        )

    candidate = raw
    try:
        parsed = urlparse(candidate if "://" in candidate else f"https://{candidate}")
        _ = parsed.port
    except ValueError:
        return None
    host = (parsed.hostname or "").strip(".")
    if (
        parsed.scheme in ("http", "https")
        and host
        and (_DOMAIN_RE.match(candidate.removeprefix("http://").removeprefix("https://")) is not None)
    ):
        url = candidate if candidate.lower().startswith(("http://", "https://")) else f"https://{candidate}"
        return IndexItem(
            item_id=f"direct:web:{url.casefold()}",
            item_type=ItemType.WEB,
            title=f"Open website: {candidate}",
            subtitle=url,
            target=url,
            domain=host.lower(),
        )
    return None


def search_actions(term: str) -> List[SearchResult]:
    encoded = quote(term, safe="")
    return [
        SearchResult(IndexItem("action:google", ItemType.WEB, "Search Google", term,
                               "https://www.google.com/search?q=" + encoded), float("inf")),
        SearchResult(IndexItem("action:files", ItemType.FILE, "Search files in Explorer", term,
                               "search-ms:query=" + encoded), float("inf")),
    ]


def parse_file_filters(query: str):
    """Extract ext: and path: filters; quote paths containing spaces."""
    filters = {}
    pattern = r'(?<!\S)(ext|path):(?:"([^"]*)"|(\S+))'
    def extract(match):
        filters[match.group(1).lower()] = match.group(2) if match.group(2) is not None else match.group(3)
        return " "
    return re.sub(pattern, extract, query, flags=re.I).strip(), filters


def _matches_file_filters(item: IndexItem, filters: dict) -> bool:
    if item.item_type != ItemType.FILE:
        return False
    extension = filters.get("ext", "").lstrip(".").casefold()
    if extension and (item.is_dir or item.extra.casefold() != extension):
        return False
    path = filters.get("path", "")
    if path:
        root = ntpath.normcase(ntpath.abspath(os.path.expandvars(os.path.expanduser(path))))
        target = ntpath.normcase(ntpath.abspath(item.target))
        try:
            if ntpath.commonpath([root, target]) != root:
                return False
        except ValueError:
            return False
    return True


class SearchEngine:
    """Main facade for Universal Spotlight Search."""

    def __init__(
        self,
        data_dir: Optional[Path] = None,
        refresh_interval_sec: float = 900.0,
        start_background: bool = True,
    ):
        self.storage = EncryptedStorage(data_dir=data_dir)
        self.cache = CacheManager(max_entries=256, ttl_seconds=45.0)
        self.behavioral = BehavioralLearning(self.storage)
        self.ranking = RankingEngine()

        self.app_indexer = AppIndexer()
        self.file_indexer = FileIndexer()
        self.browser_adapters = BrowserHistoryAdapters()

        self._refresh_interval = refresh_interval_sec
        self._stop_event = threading.Event()
        self._bg_thread: Optional[threading.Thread] = None
        self._index_lock = threading.Lock()
        self.index_revision = 0

        if start_background:
            self.start()


    def start(self) -> None:
        if self._bg_thread is not None and self._bg_thread.is_alive():
            return
        self._stop_event.clear()
        self._bg_thread = threading.Thread(target=self._background_loop, name="SpotlightIndexer", daemon=True)
        self._bg_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._bg_thread is not None and self._bg_thread.is_alive():
            self._bg_thread.join()
        self.storage.close()

    def _background_loop(self) -> None:
        # Defer initial scan briefly so UI startup stays instantaneous
        if self._stop_event.wait(3.5):
            return
        self.refresh_index_once()
        while not self._stop_event.wait(self._refresh_interval):
            self.refresh_index_once()

    def refresh_index_once(self, include_uwp: bool = True) -> Dict[str, int]:
        """Run one incremental pass across Apps, Files, and Browser History."""
        if not self._index_lock.acquire(blocking=False):
            return {"apps": 0, "files": 0, "web": 0}
        try:
            n_apps = self._upsert_chunked(self.app_indexer.collect(include_uwp=include_uwp))
            n_web = self._upsert_chunked(self.browser_adapters.collect())
            n_files = 0
            batch = []
            for item in self.file_indexer.iter_items(self._stop_event.is_set):
                batch.append(item)
                if len(batch) >= 250:
                    n_files += self._upsert_chunked(batch)
                    batch = []
            if batch:
                n_files += self._upsert_chunked(batch)
            gc.collect()
            return {"apps": n_apps, "files": n_files, "web": n_web}
        except Exception as exc:
            logger.warning("Background index refresh failed: %s", exc)
            return {"apps": 0, "files": 0, "web": 0}
        finally:
            self._index_lock.release()

    def _upsert_chunked(self, items: List[IndexItem], chunk_size: int = 250) -> int:
        if not items:
            return 0
        total = 0
        for i in range(0, len(items), chunk_size):
            if self._stop_event.is_set():
                break
            changed = self.storage.upsert_items(items[i : i + chunk_size])
            total += changed
            if changed:
                self.cache.invalidate_all()
                self.index_revision += 1
            if i + chunk_size < len(items):
                time.sleep(0.004)
        return total

    def search(
        self,
        query: str,
        limits: Optional[Dict[ItemType, int]] = None,
        cancelled: Optional[Callable[[], bool]] = None,
    ) -> GroupedResults:
        t0 = time.perf_counter()
        norm_q = self.behavioral.normalize_query(query)
        req_limits = limits or {ItemType.APP: 3, ItemType.FILE: 3, ItemType.WEB: 3}
        raw = query.strip()
        shortcut = re.fullmatch(r"(g|google|f|files|gh|github|yt|youtube):\s*(.+)", raw, re.I)
        if shortcut and not shortcut[2].startswith(("\\", "/")) and not os.path.exists(raw):
            term = shortcut[2].strip()
            local = direct_item_for_query(term)
            if local and local.item_type == ItemType.FILE:
                return GroupedResults(query, direct=SearchResult(local, float("inf")))
            provider = shortcut[1].lower()
            if provider in ("gh", "github", "yt", "youtube"):
                name, url = ("GitHub", "https://github.com/search?q=") if provider in ("gh", "github") else ("YouTube", "https://www.youtube.com/results?search_query=")
                item = IndexItem("action:" + name.lower(), ItemType.WEB, "Search " + name, term, url + quote(term, safe=""))
                return GroupedResults(query, actions=[SearchResult(item, float("inf"))])
            index = int(provider.startswith("f"))
            return GroupedResults(query, actions=[search_actions(term)[index]])

        search_query, filters = parse_file_filters(raw)
        norm_q = self.behavioral.normalize_query(search_query)

        cache_key = (
            raw,
            self.index_revision,
            req_limits.get(ItemType.APP, 3),
            req_limits.get(ItemType.FILE, 3),
            req_limits.get(ItemType.WEB, 3),
        )

        cached = self.cache.get(cache_key)
        if cached is not None:
            cached.from_cache = True
            cached.elapsed_ms = (time.perf_counter() - t0) * 1000.0
            return cached

        if filters:
            candidates = (item for item in self.storage.all_items() if _matches_file_filters(item, filters))
        elif not norm_q:
            candidates = self.storage.all_items()
        else:
            fts_q = _build_fts_query(norm_q)
            candidate_limit = max(180, sum(req_limits.values()) * 10)
            fts_hits = self.storage.fts_search(fts_q, limit=candidate_limit) if fts_q else []
            candidates = [item for item, _ in fts_hits]
            # Fuzzy fallback when FTS5 has no hits (e.g. "ytb" -> "YouTube").
            if not candidates:
                candidates = self.storage.all_items()

        grouped = self.ranking.rank(
            query=search_query,
            candidates=candidates,
            affinity_lookup=self.behavioral.get_affinity,
            limits=req_limits,
            include_unseen=bool(filters),
            cancelled=cancelled,
        )
        if cancelled and cancelled():
            return GroupedResults(query)
        grouped.query = query
        grouped.direct = None if not norm_q or filters else (
            SearchResult(item=direct_item, score=float("inf"), text_score=1.0)
            if (direct_item := direct_item_for_query(query)) is not None
            else None
        )
        path_like = re.match(r'^(?:[a-zA-Z]:[\\/]|[\\/]|\.\.?[\\/]|%[^%]+%[\\/])', raw.strip('"'))
        if raw and not filters and not path_like and not grouped.direct and not any(
            result.text_score >= 0.8
            for _, results, _ in grouped.visible_categories() for result in results
        ):
            grouped.actions = search_actions(raw)
        grouped.elapsed_ms = (time.perf_counter() - t0) * 1000.0
        grouped.from_cache = False
        self.cache.put(cache_key, grouped)
        return grouped

    def launch_item(self, item: IndexItem, query: str = "") -> bool:
        """Launch an app, file, folder, or URL and record behavioral feedback."""
        ok = False
        target = (item.target or "").strip()
        if not target:
            return False

        try:
            if item.item_type == ItemType.WEB:
                ok = bool(webbrowser.open(target))
            elif item.item_type == ItemType.FILE:
                if item.item_id == "action:files" and target.startswith("search-ms:query="):
                    os.startfile(target)
                    return True
                if os.path.exists(target):
                    os.startfile(target)  # type: ignore[attr-defined]
                    ok = True
            elif item.item_type == ItemType.APP:
                if target.startswith("shell:") or target.startswith("ms-settings:"):
                    subprocess.Popen(["explorer.exe", target], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    ok = True
                elif os.path.exists(target):
                    os.startfile(target)  # type: ignore[attr-defined]
                    ok = True
                else:
                    subprocess.Popen(target, shell=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    ok = True
        except Exception as exc:
            logger.warning("Failed to launch %s (%s): %s", item.title, target, exc)
            ok = False

        if ok and not item.item_id.startswith("action:"):
            self.behavioral.record_launch(item.item_id, query=query)
            self.cache.invalidate_all()
        return ok

    def wipe_all_history(self) -> None:
        """Delete all encrypted index and behavioral data and reset cache."""
        self.cache.invalidate_all()
        self.storage.wipe_all_data()
        # Reset indexer mtime caches so user can re-index cleanly if desired
        self.app_indexer._seen_mtimes.clear()
        self.app_indexer._uwp_loaded = False
        self.file_indexer._seen_mtimes.clear()
        self.browser_adapters._profile_mtimes.clear()
