"""Encrypted local storage using Windows DPAPI + AES-256-GCM + In-Memory SQLite FTS5."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import sqlite3
import subprocess
import threading
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import win32crypt
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .models import IndexItem, ItemType

logger = logging.getLogger("remobar.spotlight.storage")

_DEFAULT_DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "RemoBar" / "spotlight"


def _restrict_file_acl(path: Path) -> None:
    """Restrict file permissions to current Windows user only (best-effort)."""
    try:
        username = os.environ.get("USERNAME") or ""
        if not username or not path.exists():
            return
        subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{username}:(R,W)"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=3,
            check=False,
        )
    except Exception:
        pass


class EncryptedStorage:
    """DPAPI-backed AES-256-GCM encrypted SQLite store with an in-memory FTS5 search index."""

    def __init__(self, data_dir: Optional[Path] = None):
        self.data_dir = Path(data_dir) if data_dir else _DEFAULT_DATA_DIR
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "spotlight_index.db"
        self.key_path = self.data_dir / "spotlight_key.dpapi"

        self._lock = threading.RLock()
        self._dek: bytes = b""
        self._hmac_key: bytes = b""
        self._aes: Optional[AESGCM] = None

        self._disk_conn: Optional[sqlite3.Connection] = None
        self._mem_conn: Optional[sqlite3.Connection] = None
        self._by_rowid: List[IndexItem] = []
        self._folders: Dict[str, str] = {}
        self._items: Dict[str, IndexItem] = {}
        self._affinity: Dict[Tuple[str, str], Tuple[int, float]] = {}  # (norm_query, item_id) -> (hits, last_hit)

        self._init_crypto()
        self._init_databases()
        self._load_into_memory()

    # ---- Key Management (Windows DPAPI) -------------------------------------

    def _init_crypto(self) -> None:
        with self._lock:
            dek: Optional[bytes] = None
            if self.key_path.exists():
                try:
                    blob = self.key_path.read_bytes()
                    _, raw = win32crypt.CryptUnprotectData(blob, None, None, None, 0)
                    if len(raw) == 32:
                        dek = raw
                except Exception as exc:
                    logger.warning("Failed to unwrap DPAPI key, rotating key: %s", exc)

            if dek is None:
                dek = os.urandom(32)
                protected = win32crypt.CryptProtectData(
                    dek, "RemoBar_Spotlight_DEK_v1", None, None, None, 0
                )
                self.key_path.write_bytes(protected)
                _restrict_file_acl(self.key_path)

            self._dek = dek
            self._hmac_key = hashlib.sha256(b"spotlight_hmac_v1:" + dek).digest()
            self._aes = AESGCM(dek)

    def _blind_hash(self, value: str) -> str:
        return hmac.new(self._hmac_key, value.encode("utf-8"), hashlib.sha256).hexdigest()

    def _encrypt_json(self, obj: dict) -> Tuple[bytes, bytes]:
        assert self._aes is not None
        nonce = os.urandom(12)
        plaintext = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ct = self._aes.encrypt(nonce, plaintext, None)
        return nonce, ct

    def _decrypt_json(self, nonce: bytes, ct: bytes) -> Optional[dict]:
        assert self._aes is not None
        try:
            pt = self._aes.decrypt(nonce, ct, None)
            return json.loads(pt.decode("utf-8"))
        except Exception:
            return None

    # ---- Database Initialization --------------------------------------------

    def _init_databases(self) -> None:
        with self._lock:
            self._disk_conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            self._disk_conn.execute("PRAGMA journal_mode=WAL")
            self._disk_conn.execute("PRAGMA synchronous=NORMAL")
            self._disk_conn.execute("PRAGMA temp_store=MEMORY")
            self._disk_conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS items (
                    item_hash TEXT PRIMARY KEY,
                    item_type TEXT NOT NULL,
                    nonce BLOB NOT NULL,
                    ciphertext BLOB NOT NULL,
                    visit_count INTEGER NOT NULL DEFAULT 0,
                    user_launch_count INTEGER NOT NULL DEFAULT 0,
                    last_accessed REAL NOT NULL DEFAULT 0.0,
                    updated_at REAL NOT NULL DEFAULT 0.0
                );
                CREATE INDEX IF NOT EXISTS idx_items_type ON items(item_type);

                CREATE TABLE IF NOT EXISTS query_affinity (
                    affinity_hash TEXT PRIMARY KEY,
                    nonce BLOB NOT NULL,
                    ciphertext BLOB NOT NULL,
                    hits INTEGER NOT NULL DEFAULT 1,
                    last_hit REAL NOT NULL DEFAULT 0.0
                );

                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            self._disk_conn.commit()
            _restrict_file_acl(self.db_path)

            self._mem_conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._mem_conn.executescript(
                """
                CREATE VIRTUAL TABLE items_fts USING fts5(
                    content='', contentless_delete=1,
                    title,
                    subtitle,
                    domain,
                    extra,
                    tokenize='unicode61 remove_diacritics 2'
                );
                """
            )
            self._mem_conn.commit()

    def _index_item(self, item: IndexItem) -> None:
        """Keep one copy of searchable text and address FTS rows directly."""
        if item.icon_path == item.target:
            item.icon_path = item.target
        if item.item_type == ItemType.FILE:
            if len(self._folders) >= 8192:
                self._folders.clear()
            item.subtitle = self._folders.setdefault(item.subtitle, item.subtitle)

        existing = self._items.get(item.item_id)
        rowid = existing._fts_rowid if existing else len(self._by_rowid) + 1
        self._mem_conn.execute(
            "INSERT OR REPLACE INTO items_fts(rowid, title, subtitle, domain, extra) VALUES (?, ?, ?, ?, ?)",
            (rowid, item.title, item.subtitle, item.domain, item.extra),
        )
        item._fts_rowid = rowid
        if existing:
            self._by_rowid[rowid - 1] = item
        else:
            self._by_rowid.append(item)
        self._items[item.item_id] = item

    def _load_into_memory(self) -> None:
        with self._lock:
            assert self._disk_conn is not None and self._mem_conn is not None
            self._items.clear()
            self._by_rowid.clear()
            self._folders.clear()
            self._affinity.clear()
            self._mem_conn.execute("DELETE FROM items_fts")

            rows = self._disk_conn.execute(
                "SELECT item_type, nonce, ciphertext, visit_count, user_launch_count, last_accessed FROM items"
            )

            for item_type_str, nonce, ct, visit_cnt, launch_cnt, last_acc in rows:
                payload = self._decrypt_json(nonce, ct)
                if not payload:
                    continue
                try:
                    itype = ItemType(item_type_str)
                except ValueError:
                    continue
                item = IndexItem(
                    item_id=payload["id"],
                    item_type=itype,
                    title=payload.get("title", ""),
                    subtitle=payload.get("subtitle", ""),
                    target=payload.get("target", ""),
                    domain=payload.get("domain", ""),
                    icon_path=payload.get("icon_path", ""),
                    visit_count=int(visit_cnt or 0),
                    user_launch_count=int(launch_cnt or 0),
                    last_accessed=float(last_acc or 0.0),
                    is_dir=bool(payload.get("is_dir", False)),
                    extra=payload.get("extra", ""),
                )
                self._index_item(item)

            self._mem_conn.commit()

            aff_rows = self._disk_conn.execute(
                "SELECT nonce, ciphertext, hits, last_hit FROM query_affinity"
            )
            for nonce, ct, hits, last_hit in aff_rows:
                payload = self._decrypt_json(nonce, ct)
                if payload and "q" in payload and "id" in payload:
                    self._affinity[(payload["q"], payload["id"])] = (int(hits), float(last_hit))

    # ---- CRUD & Batch Upsert ------------------------------------------------

    def upsert_items(self, items: Iterable[IndexItem], preserve_user_stats: bool = True) -> int:
        """Encrypt and persist a batch of items, updating the in-memory FTS5 index."""
        item_list = list(items)
        if not item_list:
            return 0

        now = time.time()
        with self._lock:
            assert self._disk_conn is not None and self._mem_conn is not None
            disk_rows = []
            changed_count = 0
            for item in item_list:
                existing = self._items.get(item.item_id)
                if existing and preserve_user_stats:
                    item.user_launch_count = max(item.user_launch_count, existing.user_launch_count)
                    item.visit_count = max(item.visit_count, existing.visit_count)
                    item.last_accessed = max(item.last_accessed, existing.last_accessed)
                    if not item.icon_path and existing.icon_path:
                        item.icon_path = existing.icon_path

                if existing is not None and (
                    existing.title == item.title
                    and existing.subtitle == item.subtitle
                    and existing.target == item.target
                    and existing.domain == item.domain
                    and existing.icon_path == item.icon_path
                    and existing.is_dir == item.is_dir
                    and existing.extra == item.extra
                    and existing.visit_count == item.visit_count
                    and existing.user_launch_count == item.user_launch_count
                    and abs(existing.last_accessed - item.last_accessed) < 0.01
                ):
                    continue

                changed_count += 1

                payload = {
                    "id": item.item_id,
                    "title": item.title,
                    "subtitle": item.subtitle,
                    "target": item.target,
                    "domain": item.domain,
                    "icon_path": item.icon_path,
                    "is_dir": item.is_dir,
                    "extra": item.extra,
                }
                nonce, ct = self._encrypt_json(payload)
                ihash = self._blind_hash(item.item_id)
                disk_rows.append(
                    (
                        ihash,
                        item.item_type.value,
                        nonce,
                        ct,
                        item.visit_count,
                        item.user_launch_count,
                        item.last_accessed,
                        now,
                    )
                )

                self._index_item(item)

            if disk_rows:
                self._disk_conn.executemany(
                    """
                    INSERT INTO items(item_hash, item_type, nonce, ciphertext, visit_count, user_launch_count, last_accessed, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(item_hash) DO UPDATE SET
                        item_type=excluded.item_type,
                        nonce=excluded.nonce,
                        ciphertext=excluded.ciphertext,
                        visit_count=MAX(items.visit_count, excluded.visit_count),
                        user_launch_count=MAX(items.user_launch_count, excluded.user_launch_count),
                        last_accessed=MAX(items.last_accessed, excluded.last_accessed),
                        updated_at=excluded.updated_at
                    """,
                    disk_rows,
                )
                self._disk_conn.commit()
                self._mem_conn.commit()
            return changed_count

    def record_launch(self, item_id: str, norm_query: str = "") -> None:
        """Increment user_launch_count, update last_accessed, and record query affinity."""
        now = time.time()
        with self._lock:
            assert self._disk_conn is not None
            item = self._items.get(item_id)
            if item is not None:
                item.user_launch_count += 1
                item.last_accessed = now
                ihash = self._blind_hash(item_id)
                self._disk_conn.execute(
                    "UPDATE items SET user_launch_count = user_launch_count + 1, last_accessed = ? WHERE item_hash = ?",
                    (now, ihash),
                )

            if norm_query:
                key = (norm_query, item_id)
                prev_hits, _ = self._affinity.get(key, (0, 0.0))
                new_hits = prev_hits + 1
                self._affinity[key] = (new_hits, now)
                ahash = self._blind_hash(f"{norm_query}\x00{item_id}")
                nonce, ct = self._encrypt_json({"q": norm_query, "id": item_id})
                self._disk_conn.execute(
                    """
                    INSERT INTO query_affinity(affinity_hash, nonce, ciphertext, hits, last_hit)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(affinity_hash) DO UPDATE SET
                        hits = query_affinity.hits + 1,
                        last_hit = excluded.last_hit
                    """,
                    (ahash, nonce, ct, new_hits, now),
                )
            self._disk_conn.commit()

    def get_affinity(self, norm_query: str, item_id: str) -> Tuple[int, float]:
        with self._lock:
            return self._affinity.get((norm_query, item_id), (0, 0.0))

    def get_item(self, item_id: str) -> Optional[IndexItem]:
        with self._lock:
            return self._items.get(item_id)

    def all_items(self) -> List[IndexItem]:
        with self._lock:
            return self._by_rowid.copy()

    def item_count(self) -> int:
        with self._lock:
            return len(self._items)

    def fts_search(self, fts_query: str, limit: int = 120) -> List[Tuple[IndexItem, float]]:
        """Run an FTS5 BM25 query against the in-memory index."""
        if not fts_query.strip():
            return []
        with self._lock:
            assert self._mem_conn is not None
            try:
                rows = self._mem_conn.execute(
                    """
                    SELECT rowid, bm25(items_fts, 6.0, 2.0, 1.0, 1.0) AS rank_score
                    FROM items_fts
                    WHERE items_fts MATCH ?
                    ORDER BY rank_score ASC
                    LIMIT ?
                    """,
                    (fts_query, limit),
                ).fetchall()
            except sqlite3.OperationalError:
                return []

            return [(self._by_rowid[rowid - 1], float(score)) for rowid, score in rows]

    def get_meta(self, key: str, default: str = "") -> str:
        with self._lock:
            assert self._disk_conn is not None
            row = self._disk_conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
            return row[0] if row else default

    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            assert self._disk_conn is not None
            self._disk_conn.execute(
                "INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
            self._disk_conn.commit()

    def wipe_all_data(self) -> None:
        """Securely delete all indexed items, behavioral history, and rotate the DPAPI key."""
        with self._lock:
            self._items.clear()
            self._by_rowid.clear()
            self._folders.clear()
            self._affinity.clear()
            try:
                if self._mem_conn is not None:
                    self._mem_conn.close()
                if self._disk_conn is not None:
                    self._disk_conn.close()
            except Exception:
                pass
            self._mem_conn = None
            self._disk_conn = None

            for p in (
                self.db_path,
                Path(str(self.db_path) + "-wal"),
                Path(str(self.db_path) + "-shm"),
                self.key_path,
            ):
                try:
                    if p.exists():
                        p.unlink()
                except Exception as exc:
                    logger.warning("Failed to delete %s: %s", p, exc)

            self._init_crypto()
            self._init_databases()
            self._load_into_memory()

    def close(self) -> None:
        with self._lock:
            for conn in (self._mem_conn, self._disk_conn):
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
            self._mem_conn = None
            self._disk_conn = None
