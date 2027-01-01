"""Visible-row artwork. Only the GUI thread creates pixmaps or touches widgets."""
from collections import OrderedDict
from contextlib import closing
import ntpath
import sqlite3
from threading import Event

import pythoncom
import win32gui
from win32com.shell import shell, shellcon
from PyQt6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QImage, QPixmap

from ..spotlight_search.browser_adapters import BrowserHistoryAdapters
from ..spotlight_search.models import ItemType


def icon_key(item):
    if item.item_type == ItemType.WEB:
        if item.domain and item.item_id.startswith("web:"):
            return ("site", item.domain, item.extra)
        return None
    if item.target.startswith("shell:AppsFolder\\"):
        return ("shell", item.target)
    for path in (item.target, item.icon_path):
        if path and len(path) > 2 and path[1] == ":" and path[2] in "\\/":
            if item.is_dir:
                return ("folder", "")
            ext = ntpath.splitext(path)[1].lower()
            if item.item_type == ItemType.APP or ext in (".exe", ".lnk", ".ico"):
                return ("path", path)
            return ("type", ext)
    return None


def _favicon(domain, browser):
    profiles = BrowserHistoryAdapters()
    firefox = browser == "Firefox"
    paths = profiles._firefox_history_paths() if firefox else profiles._chromium_history_paths()
    sql = """
        SELECT i.data FROM moz_pages_w_icons p
        JOIN moz_icons_to_pages m ON m.page_id=p.id JOIN moz_icons i ON i.id=m.icon_id
        WHERE p.page_url >= ? AND p.page_url < ? AND length(i.data) <= 131072
        ORDER BY abs(i.width-32) LIMIT 1
    """ if firefox else """
        SELECT b.image_data FROM icon_mapping m JOIN favicon_bitmaps b ON b.icon_id=m.icon_id
        WHERE m.page_url >= ? AND m.page_url < ? AND length(b.image_data) <= 131072
        ORDER BY abs(b.width-32) LIMIT 1
    """
    for name, history in paths:
        if name != browser:
            continue
        db = history.with_name("favicons.sqlite" if firefox else "Favicons")
        try:
            with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.03)) as conn:
                for scheme in ("https://", "https://www.", "http://", "http://www."):
                    base = scheme + domain
                    row = conn.execute(sql, (base + "/", base + "0")).fetchone()
                    if row and row[0]:
                        data = row[0]
                        if (data.startswith(b"\x89PNG\r\n\x1a\n") and
                                max(int.from_bytes(data[i:i+4], "big") for i in (16, 20)) <= 256):
                            return QImage.fromData(data, b"PNG")
        except sqlite3.Error:
            continue
    return QImage()


def load_icon(key):
    kind, path, *extra = key
    if kind == "site":
        return _favicon(path, *extra)
    flags = shellcon.SHGFI_ICON
    attrs = 0
    if kind in ("folder", "type"):
        flags |= shellcon.SHGFI_USEFILEATTRIBUTES
        attrs = 16 if kind == "folder" else 128
        path = "result" + path
    elif kind == "shell":
        path = shell.SHParseDisplayName(path, 0)[0]
        flags |= shellcon.SHGFI_PIDL
    _, (handle, *_) = shell.SHGetFileInfo(path, attrs, flags)
    if not handle:
        return QImage()
    try:
        return QImage.fromHICON(handle)
    finally:
        win32gui.DestroyIcon(handle)


class _Batch(QRunnable):
    def __init__(self, keys, cancel, ready):
        super().__init__()
        self.keys, self.cancel, self.ready = keys, cancel, ready

    def run(self):
        pythoncom.CoInitialize()
        try:
            for key in self.keys:
                if self.cancel.is_set():
                    break
                try:
                    image = load_icon(key)
                except Exception:
                    image = QImage()
                if not self.cancel.is_set():
                    self.ready.emit(self.cancel, key, image)
        finally:
            pythoncom.CoUninitialize()


class LazyIcons(QObject):
    ready = pyqtSignal(object, object, QImage)

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._visible)
        self.ready.connect(self._apply, Qt.ConnectionType.QueuedConnection)
        self.cancel = Event()
        self.cache = OrderedDict()
        self.labels = {}
        view.verticalScrollBar().valueChanged.connect(self.schedule)

    def reset(self):
        self.timer.stop()
        self.cancel.set()
        self.pool.clear()
        self.labels.clear()

    def schedule(self, *_):
        self.reset()
        self.timer.start(45)

    def _visible(self):
        if not self.view.isVisible():
            return
        self.cancel = Event()
        rect = self.view.viewport().rect()
        for i in range(self.view.count()):
            row = self.view.item(i)
            bounds = self.view.visualItemRect(row)
            if bounds.top() > rect.bottom():
                break
            if not bounds.intersects(rect):
                continue
            widget = self.view.itemWidget(row)
            key = getattr(widget, "icon_key", None)
            if not key:
                continue
            if key in self.cache:
                self.cache.move_to_end(key)
                if self.cache[key] is not None:
                    widget.icon_label.setPixmap(self.cache[key])
            else:
                self.labels.setdefault(key, []).append(widget.icon_label)
        if self.labels:
            self.pool.start(_Batch(tuple(self.labels), self.cancel, self.ready))

    def _apply(self, token, key, image):
        if token is not self.cancel or token.is_set():
            return
        pixmap = None
        if not image.isNull():
            ratio = self.view.devicePixelRatioF()
            size = round(22 * ratio)
            pixmap = QPixmap.fromImage(image).scaled(
                size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            pixmap.setDevicePixelRatio(ratio)
            for label in self.labels.get(key, ()):
                label.setPixmap(pixmap)
        self.cache[key] = pixmap
        if len(self.cache) > 128:
            self.cache.popitem(last=False)
