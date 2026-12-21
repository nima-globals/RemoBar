"""Thread-safe LRU + TTL in-memory cache for Spotlight search queries."""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Optional, Tuple

from .models import GroupedResults


class CacheManager:
    """Fast LRU cache with TTL and generation-based invalidation."""

    def __init__(self, max_entries: int = 256, ttl_seconds: float = 45.0):
        self._max_entries = max(16, max_entries)
        self._ttl = max(1.0, ttl_seconds)
        self._lock = threading.Lock()
        self._cache: OrderedDict[Tuple[str, int, int, int], Tuple[float, int, GroupedResults]] = OrderedDict()
        self._generation = 0

    def get(self, key: Tuple[str, int, int, int]) -> Optional[GroupedResults]:
        now = time.monotonic()
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            ts, gen, value = entry
            if gen != self._generation or (now - ts) > self._ttl:
                del self._cache[key]
                return None
            self._cache.move_to_end(key)
            return value

    def put(self, key: Tuple[str, int, int, int], value: GroupedResults) -> None:
        now = time.monotonic()
        with self._lock:
            self._cache[key] = (now, self._generation, value)
            self._cache.move_to_end(key)
            while len(self._cache) > self._max_entries:
                self._cache.popitem(last=False)

    def invalidate_all(self) -> None:
        with self._lock:
            self._generation += 1
            self._cache.clear()
