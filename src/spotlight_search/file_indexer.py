"""Incremental Windows File, Folder, and Recent Items Indexer."""
from __future__ import annotations

from collections import deque
import ctypes
import logging
import os
from pathlib import Path
from typing import Deque, Dict, Iterable, List, Optional, Set, Tuple

from .models import IndexItem, ItemType

logger = logging.getLogger("lumabar.spotlight.file_indexer")

_SKIP_DIRS: Set[str] = {
    "node_modules", ".git", ".svn", ".hg", "__pycache__", ".venv", "venv",
    "env", "$recycle.bin", "system volume information", "appdata", ".cache",
    "dist", "build", ".next", ".nuxt", "target", "bin", "obj",
    "windows", "program files", "program files (x86)", "programdata",
    "recovery", "perflogs", "msocache", "config.msi", "windows.old", "boot",
}

_SKIP_EXTS: Set[str] = {".tmp", ".temp", ".crdownload", ".part", ".lnk", ".ini", ".db-wal", ".db-shm"}


class FileIndexer:
    """Indexes Windows Recent items and user directories incrementally."""

    def __init__(
        self,
        extra_roots: Optional[Iterable[Path]] = None,
        max_depth: int = 3,
        drive_max_depth: int = 3,
        max_items_per_run: int = 3500,
        include_fixed_drives: bool = True,
    ):
        self.extra_roots = [Path(p) for p in (extra_roots or [])]
        self.max_depth = max_depth
        self.drive_max_depth = drive_max_depth
        self.max_items_per_run = max_items_per_run
        self.include_fixed_drives = include_fixed_drives
        self._seen_mtimes: Dict[str, float] = {}

    def _fixed_non_system_drives(self) -> List[Path]:
        if os.name != "nt" or not self.include_fixed_drives:
            return []
        drives: List[Path] = []
        sys_drive = os.environ.get("SystemDrive", "C:").rstrip("\\/").upper()
        try:
            buf_len = ctypes.windll.kernel32.GetLogicalDriveStringsW(0, None)
            if buf_len <= 0:
                return []
            buf = ctypes.create_unicode_buffer(buf_len + 1)
            ctypes.windll.kernel32.GetLogicalDriveStringsW(buf_len, buf)
            raw = ctypes.wstring_at(buf, buf_len)
            for part in raw.split("\x00"):
                part = part.strip()
                if not part:
                    continue
                if part.rstrip("\\/").upper() == sys_drive:
                    continue
                if ctypes.windll.kernel32.GetDriveTypeW(part) == 3:  # DRIVE_FIXED
                    p = Path(part)
                    if p.is_dir():
                        drives.append(p)
        except Exception as e:
            logger.debug("Drive enumeration failed: %s", e)
        return drives

    def _default_roots(self) -> List[Tuple[Path, int]]:
        home = Path.home()
        user_candidates = [
            home / "Desktop",
            home / "Documents",
            home / "Downloads",
            home / "Pictures",
            home / "Videos",
            home / "Music",
        ]
        user_candidates.extend(self.extra_roots)
        seen: Set[str] = set()
        out: List[Tuple[Path, int]] = []
        for p in user_candidates:
            key = str(p).lower()
            if key not in seen and p.is_dir():
                seen.add(key)
                out.append((p, self.max_depth))
        for drv in self._fixed_non_system_drives():
            key = str(drv).lower()
            if key not in seen:
                seen.add(key)
                out.append((drv, self.drive_max_depth))
        return out

    def collect(self) -> List[IndexItem]:
        results: List[IndexItem] = []

        # 1. Windows Recent Items (strong behavioral recency signal)
        results.extend(self._collect_recent_items())

        # 2. User directories + fixed drives (BFS via os.scandir with per-root fairness cap)
        roots = self._default_roots()
        if not roots:
            return results

        total_count = 0
        per_root_cap = max(450, self.max_items_per_run // len(roots))

        for root, depth_limit in roots:
            if total_count >= self.max_items_per_run:
                break
            root_count = 0
            queue: Deque[Tuple[str, int]] = deque([(str(root), 0)])

            while queue and root_count < per_root_cap and total_count < self.max_items_per_run:
                dirpath, cur_depth = queue.popleft()
                try:
                    with os.scandir(dirpath) as it:
                        entries = list(it)
                except OSError:
                    continue

                for entry in entries:
                    if root_count >= per_root_cap or total_count >= self.max_items_per_run:
                        break
                    name = entry.name
                    if name.startswith(".") or name.startswith("$") or name.startswith("~$"):
                        continue
                    try:
                        is_dir = entry.is_dir(follow_symlinks=False)
                    except OSError:
                        continue

                    if is_dir:
                        if name.lower() in _SKIP_DIRS:
                            continue
                        item = self._make_item_from_entry(entry, is_dir=True)
                        if item is not None:
                            results.append(item)
                            root_count += 1
                            total_count += 1
                        if cur_depth + 1 < depth_limit:
                            queue.append((entry.path, cur_depth + 1))
                    else:
                        ext = os.path.splitext(name)[1].lower()
                        if ext in _SKIP_EXTS:
                            continue
                        item = self._make_item_from_entry(entry, is_dir=False)
                        if item is not None:
                            results.append(item)
                            root_count += 1
                            total_count += 1

        return results

    def _make_item_from_entry(self, entry: os.DirEntry, is_dir: bool) -> Optional[IndexItem]:
        try:
            st = entry.stat(follow_symlinks=False)
        except OSError:
            return None
        path_str = entry.path
        mtime = float(st.st_mtime)
        if self._seen_mtimes.get(path_str) == mtime:
            return None
        self._seen_mtimes[path_str] = mtime

        p = Path(path_str)
        return IndexItem(
            item_id=f"file:{path_str.lower()}",
            item_type=ItemType.FILE,
            title=entry.name,
            subtitle=str(p.parent),
            target=path_str,
            icon_path=path_str,
            last_accessed=mtime,
            is_dir=is_dir,
            extra=p.suffix.lower().lstrip("."),
        )

    def _make_item(self, path_str: str, is_dir: bool) -> Optional[IndexItem]:
        try:
            st = os.stat(path_str)
        except OSError:
            return None
        mtime = float(st.st_mtime)
        if self._seen_mtimes.get(path_str) == mtime:
            return None
        self._seen_mtimes[path_str] = mtime

        p = Path(path_str)
        parent_str = str(p.parent)
        return IndexItem(
            item_id=f"file:{path_str.lower()}",
            item_type=ItemType.FILE,
            title=p.name,
            subtitle=parent_str,
            target=path_str,
            icon_path=path_str,
            last_accessed=mtime,
            is_dir=is_dir,
            extra=p.suffix.lower().lstrip("."),
        )

    def _collect_recent_items(self) -> List[IndexItem]:
        recent_dir = Path(os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Recent"))
        if not recent_dir.is_dir():
            return []

        items: List[IndexItem] = []
        shell_obj = None
        com_inited = False
        try:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            com_inited = True
            shell_obj = win32com.client.Dispatch("WScript.Shell")
        except Exception:
            shell_obj = None

        try:
            if shell_obj is None:
                return items
            lnks = sorted(
                recent_dir.glob("*.lnk"),
                key=lambda p: p.stat().st_mtime if p.exists() else 0.0,
                reverse=True,
            )[:150]
            sc = None
            for lnk in lnks:
                try:
                    mtime = lnk.stat().st_mtime
                    lnk_str = str(lnk)
                    if self._seen_mtimes.get(lnk_str) == mtime:
                        continue
                    self._seen_mtimes[lnk_str] = mtime

                    sc = shell_obj.CreateShortCut(lnk_str)
                    target = (sc.Targetpath or "").strip()
                    sc = None
                    if not target or not os.path.exists(target):
                        continue
                    p = Path(target)
                    items.append(
                        IndexItem(
                            item_id=f"file:{target.lower()}",
                            item_type=ItemType.FILE,
                            title=p.name,
                            subtitle=str(p.parent),
                            target=target,
                            icon_path=target,
                            visit_count=2,
                            last_accessed=mtime,
                            is_dir=p.is_dir(),
                            extra=p.suffix.lower().lstrip("."),
                        )
                    )
                except Exception:
                    continue
        finally:
            shell_obj = None
            if com_inited:
                try:
                    import pythoncom
                    pythoncom.CoUninitialize()
                except Exception:
                    pass
        return items
