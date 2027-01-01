"""macOS Spotlight-inspired floating glass Universal Search UI for Windows."""
from __future__ import annotations

from threading import Event
from typing import Dict, List, Optional

from PyQt6.QtCore import (
    QEvent,
    QObject,
    QRunnable,
    QSize,
    Qt,
    QThreadPool,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import QColor, QCursor, QGuiApplication, QIcon, QKeyEvent
from PyQt6.QtWidgets import (
    QStyle,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..spotlight_search import GroupedResults, IndexItem, ItemType, SearchEngine, SearchResult
from . import icons
from .lazy_icons import LazyIcons, icon_key


class _SearchWorkerSignals(QObject):
    finished = pyqtSignal(int, object)  # seq_id, GroupedResults


class _SearchWorker(QRunnable):
    def __init__(self, engine: SearchEngine, query: str, limits: Dict[ItemType, int], seq_id: int, cancel: Event):
        super().__init__()
        self.engine = engine
        self.query = query
        self.limits = dict(limits)
        self.seq_id = seq_id
        self.cancel = cancel
        self.signals = _SearchWorkerSignals()

    def run(self) -> None:
        res = self.engine.search(self.query, limits=self.limits, cancelled=self.cancel.is_set)
        if self.cancel.is_set():
            return
        self.signals.finished.emit(self.seq_id, res)


_CODE_EXTS = {"PY", "JS", "TS", "TSX", "JSX", "HTML", "CSS", "JSON", "SQL", "SH", "PS1", "BAT", "YML", "YAML"}
_ARCHIVE_EXTS = {"ZIP", "RAR", "7Z", "GZ", "TAR", "TGZ"}
_IMAGE_EXTS = {"PNG", "JPG", "JPEG", "WEBP", "ICO", "AVIF", "SVG", "BMP", "GIF"}


def _classify_badge(item: IndexItem) -> tuple[str, str, str]:
    """Return (badge_text, icon_name, accent_hex) for specialized result pills."""
    if item.item_type == ItemType.WEB:
        return ("Web", "globe", "#38bdf8")

    if item.item_type == ItemType.FILE:
        if item.is_dir:
            return ("Folder", "disk", "#fbbf24")
        ext = (item.extra or "").upper()
        if ext in _CODE_EXTS:
            return (ext, "terminal", "#a78bfa")
        if ext in _ARCHIVE_EXTS:
            return (ext, "layers", "#f59e0b")
        if ext in _IMAGE_EXTS:
            return (ext, "sparkles", "#f472b6")
        return (ext or "File", "copy", "#94a3b8")

    target = (item.target or "").lower()
    if target.startswith("ms-settings:"):
        return ("Settings", "settings", "#60a5fa")
    if target.startswith("control.exe") or ".cpl" in target:
        return ("Control Panel", "shield", "#fbbf24")
    if target.endswith(".msc") or target in ("cmd.exe", "powershell.exe", "taskmgr.exe", "regedit.exe", "resmon.exe"):
        return ("System Tool", "terminal", "#34d399")
    return ("App", "layers", "#a78bfa")


class _ResultRowWidget(QWidget):
    """Compact type-specific row for Apps, Files, and Websites."""

    def __init__(self, result: SearchResult, icon: QIcon, parent=None):
        super().__init__(parent)
        item = result.item
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 5, 10, 5)
        row.setSpacing(10)

        self.icon_key = icon_key(item)
        self.icon_label = icon_lbl = QLabel()
        icon_lbl.setFixedSize(26, 26)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if not icon.isNull():
            icon_lbl.setPixmap(icon.pixmap(22, 22))
        else:
            fallback = "globe" if item.item_type == ItemType.WEB else ("disk" if item.is_dir else "terminal")
            icon_lbl.setPixmap(icons.get_pixmap(fallback, 18, "#38bdf8"))
        row.addWidget(icon_lbl)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)

        title_lbl = QLabel(item.title)
        title_lbl.setStyleSheet("color: #f8fafc; font-size: 13px; font-weight: 600; background: transparent;")
        title_lbl.setMaximumWidth(450)
        text_col.addWidget(title_lbl)

        if item.item_type == ItemType.FILE and item.subtitle:
            sub_lbl = QLabel(item.subtitle)
            sub_lbl.setStyleSheet("color: rgba(148, 163, 184, 0.85); font-size: 11px; background: transparent;")
            sub_lbl.setMaximumWidth(450)
            text_col.addWidget(sub_lbl)
        elif item.item_type == ItemType.WEB and item.domain:
            sub_lbl = QLabel(item.domain)
            sub_lbl.setStyleSheet("color: rgba(56, 189, 248, 0.85); font-size: 11px; background: transparent;")
            sub_lbl.setMaximumWidth(450)
            text_col.addWidget(sub_lbl)

        row.addLayout(text_col, 1)

        badge_text, badge_icon, badge_color = _classify_badge(item)
        badge_pill = QFrame()
        badge_pill.setObjectName("SpotlightBadgePill")
        badge_pill.setStyleSheet(
            "QFrame#SpotlightBadgePill {"
            "  background: rgba(255, 255, 255, 0.06);"
            "  border: 1px solid rgba(255, 255, 255, 0.09);"
            "  border-radius: 6px;"
            "}"
        )
        pill_lay = QHBoxLayout(badge_pill)
        pill_lay.setContentsMargins(6, 2, 7, 2)
        pill_lay.setSpacing(5)

        b_icon_lbl = QLabel()
        b_icon_lbl.setFixedSize(13, 13)
        b_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        b_icon_lbl.setStyleSheet("background: transparent; border: none;")
        b_icon_lbl.setPixmap(icons.get_pixmap(badge_icon, 12, badge_color))
        pill_lay.addWidget(b_icon_lbl)

        b_text_lbl = QLabel(badge_text)
        b_text_lbl.setStyleSheet(
            f"color: {badge_color}; font-size: 10px; font-weight: 600; background: transparent; border: none;"
        )
        pill_lay.addWidget(b_text_lbl)
        row.addWidget(badge_pill)


class UniversalSpotlightWindow(QWidget):
    """Centered floating glass-style Universal Spotlight Search window."""

    def __init__(self, engine: SearchEngine, parent=None):
        super().__init__(parent)
        self.engine = engine
        self._cancel = Event()
        self._icon_cache: Dict[str, QIcon] = {}
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self.setWindowTitle("RemoBar")
        self._search_seq = 0
        self._pending_enter = None
        self._limits: Dict[ItemType, int] = {ItemType.APP: 3, ItemType.FILE: 3, ItemType.WEB: 3}
        self._last_results: Optional[GroupedResults] = None
        self._index_revision = getattr(engine, "index_revision", 0)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.setFixedWidth(680)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(85)
        self._debounce.timeout.connect(self._run_search)

        self._index_timer = QTimer(self)
        self._index_timer.setInterval(1200)
        self._index_timer.timeout.connect(self._refresh_index_results)
        self._index_timer.start()

        self._build_ui()
        self.lazy_icons = LazyIcons(self.results_list)
        self.installEventFilter(self)
        for child in self.findChildren(QWidget):
            child.installEventFilter(self)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 22)

        self.card = QFrame()
        self.card.setObjectName("SpotlightGlassCard")
        self.card.setStyleSheet(
            """
            #SpotlightGlassCard {
                background-color: rgba(15, 23, 42, 236);
                border: 1.5px solid rgba(56, 189, 248, 0.30);
                border-radius: 18px;
            }
            """
        )

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(14, 12, 14, 10)
        card_layout.setSpacing(8)

        # Search Bar Row
        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        search_icon = QLabel()
        search_icon.setFixedSize(24, 24)
        search_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        search_icon.setPixmap(icons.get_pixmap("search", 18, "#38bdf8"))
        top_row.addWidget(search_icon)

        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText("Search apps, files, folders, and websites...")
        self.input_box.setStyleSheet(
            """
            QLineEdit {
                background: transparent;
                border: none;
                color: #f8fafc;
                font-size: 17px;
                font-weight: 500;
                padding: 4px 2px;
                selection-background-color: rgba(56, 189, 248, 0.35);
            }
            """
        )
        self.input_box.textChanged.connect(self._on_text_changed)
        self.input_box.installEventFilter(self)
        top_row.addWidget(self.input_box, 1)

        self.btn_clear = QPushButton("✕")
        self.btn_clear.setFixedSize(24, 24)
        self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,0.08); color: #cbd5e1; border: none; border-radius: 12px; font-size: 11px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.16); color: #ffffff; }"
        )
        self.btn_clear.clicked.connect(self._clear_query)
        self.btn_clear.hide()
        top_row.addWidget(self.btn_clear)
        self.settings_button = QPushButton()
        self.settings_button.setAccessibleName("Settings")
        self.settings_button.setToolTip("Settings")
        self.settings_button.setFixedSize(28, 28)
        self.settings_button.setIcon(icons.get_icon("settings", 18, "#cbd5e1"))
        self.settings_button.setStyleSheet("QPushButton {border:none;border-radius:14px;background:#253145} QPushButton:hover {background:#395470}")
        top_row.addWidget(self.settings_button)

        card_layout.addLayout(top_row)

        # Divider
        self.divider = QFrame()
        self.divider.setFixedHeight(1)
        self.divider.setStyleSheet("background: rgba(148, 163, 184, 0.16); border: none;")
        card_layout.addWidget(self.divider)

        # Results List
        self.results_list = QListWidget()
        self.results_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results_list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.results_list.setSpacing(2)
        self.results_list.setStyleSheet(
            """
            QListWidget {
                background: transparent;
                border: none;
                outline: none;
            }
            QListWidget::item {
                border-radius: 9px;
                padding: 1px;
                background: transparent;
            }
            QListWidget::item:selected {
                background: rgba(56, 189, 248, 0.22);
                border: 1px solid rgba(56, 189, 248, 0.40);
            }
            QListWidget::item:hover:!selected {
                background: rgba(255, 255, 255, 0.06);
            }
            """
        )
        self.results_list.itemActivated.connect(self._on_item_activated)
        self.results_list.itemClicked.connect(self._on_item_activated)
        card_layout.addWidget(self.results_list)

        # Frosted low-height footer bar
        self.footer_bar = QFrame()
        self.footer_bar.setObjectName("SpotlightFooterBar")
        self.footer_bar.setFixedHeight(28)
        self.footer_bar.setStyleSheet(
            "QFrame#SpotlightFooterBar {"
            "  background-color: rgba(30, 41, 59, 210);"
            "  border-top: 1px solid rgba(148, 163, 184, 0.16);"
            "  border-radius: 10px;"
            "}"
        )
        footer = QHBoxLayout(self.footer_bar)
        footer.setContentsMargins(10, 0, 8, 0)
        self.status_lbl = QLabel("↑↓ Navigate · ↵ Open · Esc Close")
        self.status_lbl.setStyleSheet("color: rgba(148, 163, 184, 0.85); font-size: 11px; background: transparent;")
        footer.addWidget(self.status_lbl, 1)

        self.btn_wipe = QPushButton("Clear History")
        self.btn_wipe.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_wipe.setStyleSheet(
            "QPushButton { background: transparent; border: none; color: rgba(248, 113, 113, 0.82); font-size: 11px; padding: 2px 6px; }"
            "QPushButton:hover { color: #f87171; text-decoration: underline; }"
        )
        self.btn_wipe.clicked.connect(self._confirm_wipe)
        footer.addWidget(self.btn_wipe)
        card_layout.addWidget(self.footer_bar)

        outer.addWidget(self.card)
        self._adjust_height(0)

    # ---- Show / Toggle / Positioning ----------------------------------------

    def toggle_spotlight(self) -> None:
        if self.isVisible():
            self.hide_spotlight()
        else:
            self.show_spotlight()

    def show_spotlight(self) -> None:
        self._limits = {ItemType.APP: 3, ItemType.FILE: 3, ItemType.WEB: 3}
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = geo.center().x() - (self.width() // 2)
            y = geo.top() + int(geo.height() * 0.20)
            self.move(x, y)

        self.show()
        self.raise_()
        self.activateWindow()
        self.input_box.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        self.input_box.selectAll()
        self._run_search()

    def hide_spotlight(self) -> None:
        self._search_seq += 1
        self._cancel.set()
        self._pending_enter = None
        self._pool.clear()
        self._debounce.stop()
        self.lazy_icons.reset()
        self.results_list.clear()
        self._last_results = None
        self.hide()

    def _clear_query(self) -> None:
        self.input_box.clear()
        self.input_box.setFocus()

    # ---- Search Execution ---------------------------------------------------

    def _refresh_index_results(self) -> None:
        revision = getattr(self.engine, "index_revision", 0)
        if (revision != self._index_revision and self.isVisible() and self._last_results is not None
                and not self._debounce.isActive() and self._pool.activeThreadCount() == 0
                and self._pending_enter is None):
            self._index_revision = revision
            self._run_search()

    def _on_text_changed(self, text: str) -> None:
        self.btn_clear.setVisible(bool(text))
        self._limits = {ItemType.APP: 3, ItemType.FILE: 3, ItemType.WEB: 3}
        self._search_seq += 1
        self._cancel.set()
        self._pending_enter = None
        self._pool.clear()
        self.lazy_icons.reset()
        self.results_list.clear()
        self._last_results = None
        self._debounce.start()

    def _run_search(self) -> None:
        self._search_seq += 1
        seq = self._search_seq
        query = self.input_box.text()
        self._debounce.stop()
        self._cancel.set()
        self._pool.clear()
        self._cancel = Event()
        worker = _SearchWorker(self.engine, query, self._limits, seq, self._cancel)
        worker.signals.finished.connect(self._on_search_finished)
        self._pool.start(worker)

    def _on_search_finished(self, seq_id: int, grouped: GroupedResults) -> None:
        if seq_id != self._search_seq:
            return
        self._last_results = grouped
        self._render_results(grouped)
        if self._pending_enter == seq_id and self.isVisible():
            self._pending_enter = None
            current = self.results_list.currentItem()
            if current is not None:
                self._on_item_activated(current)

    # ---- Rendering ----------------------------------------------------------

    def _get_icon(self, item: IndexItem) -> QIcon:
        if item.item_type == ItemType.WEB:
            cache_key = "__web__"
        elif item.item_type == ItemType.FILE and item.is_dir:
            cache_key = "__dir__"
        elif item.item_type == ItemType.APP:
            t = (item.target or "").lower()
            if t.startswith("ms-settings:"):
                cache_key = "__win_settings__"
            elif t.startswith("control.exe") or ".cpl" in t:
                cache_key = "__win_cpl__"
            elif t.endswith(".msc"):
                cache_key = "__win_msc__"
            else:
                cache_key = "__app__"
        else:
            cache_key = "__file__"

        if cache_key in self._icon_cache:
            return self._icon_cache[cache_key]

        icon = QIcon()
        if cache_key == "__web__":
            icon = icons.get_icon("globe", 18, "#38bdf8")
        elif cache_key == "__dir__":
            icon = icons.get_icon("disk", 18, "#fbbf24")
        elif cache_key == "__win_settings__":
            icon = icons.get_icon("settings", 18, "#60a5fa")
        elif cache_key == "__win_cpl__":
            icon = icons.get_icon("shield", 18, "#fbbf24")
        elif cache_key == "__win_msc__":
            icon = icons.get_icon("terminal", 18, "#34d399")
        elif cache_key == "__file__":
            icon = self.style().standardIcon(QStyle.StandardPixmap.SP_FileIcon)
        else:
            icon = icons.get_icon("terminal", 18, "#a78bfa")

        self._icon_cache[cache_key] = icon
        return icon

    def _render_results(self, grouped: GroupedResults) -> None:
        current = self.results_list.currentItem()
        selected = current.data(Qt.ItemDataRole.UserRole) if current is not None else None
        self.lazy_icons.reset()
        self.results_list.setUpdatesEnabled(False)
        try:
            self.results_list.clear()
            cats = grouped.visible_categories()
            if not cats and grouped.direct is None and not grouped.actions:
                self.results_list.hide()
                self.divider.hide()
                self.status_lbl.setText(
                    "No matches found" if grouped.query.strip() else "Type to search apps, files, and web history"
                )
                self._adjust_height(0)
                return

            self.divider.show()
            self.results_list.show()

            cat_titles = {
                ItemType.APP: "Applications",
                ItemType.FILE: "Files & Folders",
                ItemType.WEB: "Websites",
            }

            total_height = 0
            first_selectable_row: Optional[int] = None

            # Obvious query actions intentionally outrank every indexed category.
            for direct in ([grouped.direct] if grouped.direct else grouped.actions):
                row_item = QListWidgetItem()
                row_item.setSizeHint(QSize(0, 48))
                row_item.setData(Qt.ItemDataRole.UserRole, ("item", direct.item))
                self.results_list.addItem(row_item)
                self.results_list.setItemWidget(row_item, _ResultRowWidget(direct, self._get_icon(direct.item)))
                if first_selectable_row is None:
                    first_selectable_row = self.results_list.count() - 1
                total_height += 52

            for itype, shown, total_avail in cats:
                # Category Header
                hdr_item = QListWidgetItem()
                hdr_item.setFlags(Qt.ItemFlag.NoItemFlags)
                hdr_item.setSizeHint(QSize(0, 24))
                hdr_lbl = QLabel(f"  {cat_titles[itype].upper()}")
                hdr_lbl.setStyleSheet(
                    "color: rgba(148, 163, 184, 0.85); font-size: 10px; font-weight: 700; letter-spacing: 0.8px; padding-top: 4px;"
                )
                self.results_list.addItem(hdr_item)
                self.results_list.setItemWidget(hdr_item, hdr_lbl)
                total_height += 26

                # Result Rows
                for res in shown:
                    row_item = QListWidgetItem()
                    row_h = 44 if res.item.item_type in (ItemType.FILE, ItemType.WEB) else 38
                    row_item.setSizeHint(QSize(0, row_h))
                    row_item.setData(Qt.ItemDataRole.UserRole, ("item", res.item))
                    self.results_list.addItem(row_item)
                    self.results_list.setItemWidget(row_item, _ResultRowWidget(res, self._get_icon(res.item)))
                    if first_selectable_row is None:
                        first_selectable_row = self.results_list.count() - 1
                    total_height += row_h + 2

                # "More" button if additional ranked results exist
                remaining = total_avail - len(shown)
                if remaining > 0:
                    more_item = QListWidgetItem()
                    more_item.setSizeHint(QSize(0, 26))
                    more_item.setData(Qt.ItemDataRole.UserRole, ("more", itype))
                    more_lbl = QLabel(f"    Show {min(remaining, 8)} more {cat_titles[itype].lower()} ({remaining} available)...")
                    more_lbl.setStyleSheet(
                        "color: rgba(56, 189, 248, 0.9); font-size: 11px; font-weight: 600; padding-left: 36px;"
                    )
                    self.results_list.addItem(more_item)
                    self.results_list.setItemWidget(more_item, more_lbl)
                    total_height += 28

            if first_selectable_row is not None:
                self.results_list.setCurrentRow(first_selectable_row)
                if selected and selected[0] == "item":
                    for row in range(self.results_list.count()):
                        data = self.results_list.item(row).data(Qt.ItemDataRole.UserRole)
                        if data and data[0] == "item" and data[1].item_id == selected[1].item_id:
                            self.results_list.setCurrentRow(row)
                            break

            total_shown = len(grouped.actions) + sum(len(s) for _, s, _ in cats) + (1 if grouped.direct is not None else 0)
            cache_tag = " · cached" if grouped.from_cache else ""
            self.status_lbl.setText(
                f"{total_shown} results · {grouped.elapsed_ms:.1f} ms{cache_tag} · ↑↓ Navigate · ↵ Open"
            )
            self._adjust_height(total_height)
        finally:
            self.results_list.setUpdatesEnabled(True)
            self.lazy_icons.schedule()

    def _adjust_height(self, list_content_h: int) -> None:
        capped_list_h = min(460, list_content_h)
        if capped_list_h > 0:
            self.results_list.setFixedHeight(capped_list_h + 6)
            target_h = 158 + capped_list_h + 6
        else:
            self.results_list.setFixedHeight(0)
            target_h = 134
        self.setFixedHeight(target_h)

    # ---- Interaction & Keyboard Navigation ----------------------------------

    def _on_item_activated(self, list_item: QListWidgetItem) -> None:
        data = list_item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind, payload = data
        if kind == "more":
            itype: ItemType = payload
            self._limits[itype] = self._limits.get(itype, 3) + 8
            self._run_search()
            self.input_box.setFocus()
        elif kind == "item":
            item: IndexItem = payload
            query = self.input_box.text()
            self.hide_spotlight()
            self.engine.launch_item(item, query=query)

    def _move_selection(self, step: int) -> None:
        count = self.results_list.count()
        if count == 0:
            return
        cur = self.results_list.currentRow()
        idx = cur
        for _ in range(count):
            idx = (idx + step) % count
            it = self.results_list.item(idx)
            if it is not None and (it.flags() & Qt.ItemFlag.ItemIsSelectable):
                self.results_list.setCurrentRow(idx)
                self.results_list.scrollToItem(it)
                return

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is self and self.isVisible() and event.type() == QEvent.Type.WindowDeactivate:
            self.hide_spotlight()
            return False

        if event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.hide_spotlight()
            return True

        if obj is self.input_box and event.type() == QEvent.Type.KeyPress:
            ke: QKeyEvent = event  # type: ignore[assignment]
            key = ke.key()
            if key == Qt.Key.Key_Down:
                self._move_selection(1)
                return True
            if key == Qt.Key.Key_Up:
                self._move_selection(-1)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                cur = self.results_list.currentItem()
                if cur is not None:
                    self._on_item_activated(cur)
                elif self.input_box.text().strip() and self._last_results is None:
                    if self._debounce.isActive():
                        self._debounce.stop()
                        self._run_search()
                    self._pending_enter = self._search_seq
                return True
        return super().eventFilter(obj, event)

    def _confirm_wipe(self) -> None:
        ret = QMessageBox.question(
            self,
            "Clear RemoBar History",
            "Delete all locally encrypted RemoBar index data and behavioral history?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ret == QMessageBox.StandardButton.Yes:
            self.lazy_icons.reset()
            self.lazy_icons.cache.clear()
            self.engine.wipe_all_history()
            self._run_search()
            self.input_box.setFocus()
