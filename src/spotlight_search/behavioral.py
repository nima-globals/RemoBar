"""Behavioral learning module: records user launches & query-item affinity."""
from __future__ import annotations

from .storage import EncryptedStorage


class BehavioralLearning:
    """Passively tracks launch frequencies, timestamps, and query-to-item affinity."""

    def __init__(self, storage: EncryptedStorage):
        self._storage = storage

    @staticmethod
    def normalize_query(query: str) -> str:
        return " ".join((query or "").strip().lower().split())

    def record_launch(self, item_id: str, query: str = "") -> None:
        norm_q = self.normalize_query(query)
        self._storage.record_launch(item_id, norm_q)

    def get_affinity(self, norm_query: str, item_id: str) -> tuple[int, float]:
        if not norm_query:
            return (0, 0.0)
        return self._storage.get_affinity(norm_query, item_id)
