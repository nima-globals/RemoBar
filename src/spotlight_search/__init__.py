"""Universal Spotlight Search package for Windows."""
from .engine import SearchEngine
from .models import GroupedResults, IndexItem, ItemType, SearchResult

__all__ = [
    "SearchEngine",
    "GroupedResults",
    "IndexItem",
    "ItemType",
    "SearchResult",
]
