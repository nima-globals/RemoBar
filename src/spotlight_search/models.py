"""Data models for Universal Spotlight Search."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


class ItemType(str, Enum):
    APP = "app"
    FILE = "file"
    WEB = "web"


@dataclass(slots=True)
class IndexItem:
    item_id: str
    item_type: ItemType
    title: str
    subtitle: str  # path for file, domain/url for web, publisher/desc for app
    target: str    # executable/lnk/uri for app, full path for file, url for web
    domain: str = ""
    icon_path: str = ""
    visit_count: int = 0
    user_launch_count: int = 0
    last_accessed: float = 0.0
    is_dir: bool = False
    extra: str = ""
    _fts_rowid: int = field(default=0, init=False, repr=False, compare=False)


@dataclass(slots=True)
class SearchResult:
    item: IndexItem
    score: float
    text_score: float = 0.0
    freq_score: float = 0.0
    recency_score: float = 0.0
    affinity_score: float = 0.0
    type_score: float = 0.0


@dataclass(slots=True)
class GroupedResults:
    query: str
    # A query-derived action (URL or existing Windows path) that must always be
    # rendered before indexed/category results.
    direct: Optional[SearchResult] = None
    apps: List[SearchResult] = field(default_factory=list)
    files: List[SearchResult] = field(default_factory=list)
    web: List[SearchResult] = field(default_factory=list)
    total_apps: int = 0
    total_files: int = 0
    total_web: int = 0
    elapsed_ms: float = 0.0
    from_cache: bool = False
    actions: List[SearchResult] = field(default_factory=list)

    def visible_categories(self) -> List[tuple[ItemType, List[SearchResult], int]]:
        """Return non-empty categories in display order with (type, shown, total)."""
        cats: List[tuple[ItemType, List[SearchResult], int]] = []
        if self.apps:
            cats.append((ItemType.APP, self.apps, self.total_apps))
        if self.files:
            cats.append((ItemType.FILE, self.files, self.total_files))
        if self.web:
            cats.append((ItemType.WEB, self.web, self.total_web))
        return cats
