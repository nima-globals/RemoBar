"""Tunable weighted ranking engine with text, frequency, recency, affinity, and type signals."""
from __future__ import annotations

import heapq
import math
import re
import time
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from .models import GroupedResults, IndexItem, ItemType, SearchResult

_TOKEN_RE = re.compile(r"[\s\-_./\\:]+")
_DOMAIN_HINT_RE = re.compile(r"^(https?://|www\.)|\.[a-z]{2,6}(/|$)", re.IGNORECASE)
_FILE_HINT_RE = re.compile(r"([a-zA-Z]:\\|/|\\|\.(pdf|docx?|xlsx?|pptx?|txt|md|py|js|ts|json|zip|rar|png|jpe?g|mp4|csv)$)", re.IGNORECASE)


@dataclass(slots=True)
class RankingWeights:
    text: float = 0.48
    frequency: float = 0.17
    recency: float = 0.15
    affinity: float = 0.12
    type_relevance: float = 0.08
    recency_tau_hours: float = 168.0


def _fuzzy_subsequence_score(query: str, text: str) -> float:
    """Return 0.0..0.55 fuzzy subsequence match score with compactness bonus."""
    if not query or not text or len(query) > len(text):
        return 0.0
    qlen = len(query)
    first_idx = -1
    last_idx = -1
    consecutive = 0
    max_consecutive = 0

    for ch in query:
        ti = text.find(ch, last_idx + 1)
        if ti < 0:
            return 0.0
        if first_idx == -1:
            first_idx = ti
        consecutive = consecutive + 1 if last_idx == ti - 1 else 1
        max_consecutive = max(max_consecutive, consecutive)
        last_idx = ti

    span = max(1, (last_idx - first_idx + 1))
    density = qlen / span
    streak_bonus = max_consecutive / qlen
    return min(0.55, 0.22 + 0.20 * density + 0.13 * streak_bonus)


def compute_text_score(query_l: str, tokens: List[str], item: IndexItem) -> float:
    """Compute normalized text relevance in [0.0, 1.0]."""
    title_l = item.title.lower()
    domain_l = item.domain.lower()
    sub_l = item.subtitle.lower()

    if not query_l:
        return 0.5

    # A single token needs its first character even for a subsequence match.
    if len(tokens) <= 1 and query_l[0] not in title_l and query_l[0] not in domain_l and query_l[0] not in sub_l:
        return 0.0

    # Exact match
    if query_l == title_l or (domain_l and query_l == domain_l):
        return 1.0

    # Prefix match
    if title_l.startswith(query_l) or (domain_l and domain_l.startswith(query_l)):
        return 0.90

    # Word-boundary prefix match
    title_words = [w for w in _TOKEN_RE.split(title_l) if w]
    if any(w.startswith(query_l) for w in title_words):
        return 0.80

    # Multi-token matching
    if len(tokens) > 1:
        matched = 0
        token_scores = []
        haystack = f"{title_l} {domain_l} {sub_l}"
        for tok in tokens:
            if tok in title_l or (domain_l and tok in domain_l):
                matched += 1
                token_scores.append(0.85 if any(w.startswith(tok) for w in title_words) else 0.70)
            elif tok in haystack:
                matched += 1
                token_scores.append(0.50)
            else:
                fz = _fuzzy_subsequence_score(tok, title_l)
                if fz > 0:
                    matched += 1
                token_scores.append(fz)
        if matched == len(tokens):
            return min(0.88, sum(token_scores) / len(tokens))
        if matched > 0:
            return min(0.60, (sum(token_scores) / len(tokens)) * 0.75)

    # Substring match
    if query_l in title_l:
        pos_penalty = min(0.10, title_l.index(query_l) * 0.005)
        return 0.72 - pos_penalty
    if domain_l and query_l in domain_l:
        return 0.68
    if query_l in sub_l:
        return 0.50

    # Fuzzy subsequence fallback
    fz_title = _fuzzy_subsequence_score(query_l, title_l)
    if fz_title > 0:
        return fz_title
    if domain_l:
        fz_dom = _fuzzy_subsequence_score(query_l, domain_l)
        if fz_dom > 0:
            return fz_dom * 0.9
    return 0.0


def _type_relevance_map(query_l: str) -> Dict[ItemType, float]:
    if not query_l:
        return {ItemType.APP: 0.85, ItemType.WEB: 0.75, ItemType.FILE: 0.70}
    if _DOMAIN_HINT_RE.search(query_l):
        return {ItemType.WEB: 1.0, ItemType.APP: 0.50, ItemType.FILE: 0.40}
    if _FILE_HINT_RE.search(query_l):
        return {ItemType.FILE: 1.0, ItemType.APP: 0.50, ItemType.WEB: 0.30}
    if len(query_l) <= 5:
        return {ItemType.APP: 0.90, ItemType.WEB: 0.70, ItemType.FILE: 0.60}
    return {ItemType.APP: 0.78, ItemType.WEB: 0.74, ItemType.FILE: 0.68}


class RankingEngine:
    """Scores candidate items and dynamically allocates category display slots."""

    def __init__(self, weights: Optional[RankingWeights] = None):
        self.weights = weights or RankingWeights()

    def rank(
        self,
        query: str,
        candidates: Iterable[IndexItem],
        affinity_lookup: Callable[[str, str], Tuple[int, float]],
        limits: Optional[Dict[ItemType, int]] = None,
        now: Optional[float] = None,
        include_unseen: bool = False,
        cancelled: Optional[Callable[[], bool]] = None,
    ) -> GroupedResults:
        t_start = time.perf_counter()
        now_ts = now if now is not None else time.time()
        norm_q = " ".join(query.strip().lower().split())
        tokens = [t for t in _TOKEN_RE.split(norm_q) if t]
        type_map = _type_relevance_map(norm_q)
        w = self.weights

        # Dynamic slot allocation: default 3 per category (9 total budget),
        # redistributing unused slots from empty/small categories to others.
        req_limits = limits or {ItemType.APP: 3, ItemType.FILE: 3, ItemType.WEB: 3}
        base_apps = req_limits.get(ItemType.APP, 3)
        base_files = req_limits.get(ItemType.FILE, 3)
        base_web = req_limits.get(ItemType.WEB, 3)

        is_default_view = (base_apps == 3 and base_files == 3 and base_web == 3)
        # Default redistribution can give one category up to six slots.
        caps = {kind: 6 if is_default_view else max(0, req_limits.get(kind, 3)) for kind in ItemType}
        heaps = {kind: [] for kind in ItemType}
        counts = dict.fromkeys(ItemType, 0)

        for i, item in enumerate(candidates):
            if cancelled and i % 64 == 0 and cancelled():
                return GroupedResults(query)
            text_s = compute_text_score(norm_q, tokens, item) if norm_q else 0.45
            if norm_q and text_s < 0.18:
                continue

            # Usage frequency (log-normalized so frequency never dominates text relevance)
            eff_freq = item.visit_count + (item.user_launch_count * 2.5)
            freq_s = min(1.0, math.log1p(max(0.0, eff_freq)) / math.log1p(120.0))

            # Recency with exponential decay
            if item.last_accessed > 0:
                age_hours = max(0.0, (now_ts - item.last_accessed) / 3600.0)
                recency_s = math.exp(-age_hours / w.recency_tau_hours)
            else:
                recency_s = 0.0

            # Query-item behavioral affinity
            aff_hits, aff_ts = affinity_lookup(norm_q, item.item_id) if norm_q else (0, 0.0)
            if aff_hits > 0:
                aff_age_h = max(0.0, (now_ts - aff_ts) / 3600.0) if aff_ts > 0 else 0.0
                aff_s = min(1.0, math.log1p(aff_hits * 2.0) / math.log1p(12.0)) * math.exp(-aff_age_h / 720.0)
            else:
                aff_s = 0.0

            type_s = type_map.get(item.item_type, 0.65)

            # Empty query mode: rely on launch frequency + recency + type
            if not norm_q:
                if not include_unseen and item.user_launch_count == 0 and item.last_accessed == 0:
                    continue
                total = 0.45 * freq_s + 0.40 * recency_s + 0.15 * type_s
            else:
                total = (
                    w.text * text_s
                    + w.frequency * freq_s
                    + w.recency * recency_s
                    + w.affinity * aff_s
                    + w.type_relevance * type_s
                )

            kind = item.item_type
            counts[kind] += 1
            heap = heaps[kind]
            cap = caps[kind]
            if not cap or (len(heap) >= cap and total <= heap[0][0]):
                continue
            res = SearchResult(
                item=item,
                score=total,
                text_score=text_s,
                freq_score=freq_s,
                recency_score=recency_s,
                affinity_score=aff_s,
                type_score=type_s,
            )
            # Earlier candidates win ties, matching the original stable sort.
            entry = (total, -i, res)
            if len(heap) < cap:
                heapq.heappush(heap, entry)
            else:
                heapq.heapreplace(heap, entry)

        def top(kind, limit):
            return [entry[2] for entry in sorted(heaps[kind], reverse=True)[:limit]]

        if is_default_view:
            alloc = {
                ItemType.APP: min(3, counts[ItemType.APP]),
                ItemType.FILE: min(3, counts[ItemType.FILE]),
                ItemType.WEB: min(3, counts[ItemType.WEB]),
            }
            used = sum(alloc.values())
            spare = max(0, 9 - used)
            pools = [
                (ItemType.APP, counts[ItemType.APP]),
                (ItemType.WEB, counts[ItemType.WEB]),
                (ItemType.FILE, counts[ItemType.FILE]),
            ]
            while spare > 0:
                progressed = False
                for itype, total_avail in pools:
                    if spare <= 0:
                        break
                    if alloc[itype] < total_avail and alloc[itype] < 6:
                        alloc[itype] += 1
                        spare -= 1
                        progressed = True
                if not progressed:
                    break
            lim_apps, lim_files, lim_web = alloc[ItemType.APP], alloc[ItemType.FILE], alloc[ItemType.WEB]
        else:
            lim_apps, lim_files, lim_web = base_apps, base_files, base_web

        elapsed_ms = (time.perf_counter() - t_start) * 1000.0
        return GroupedResults(
            query=query,
            apps=top(ItemType.APP, lim_apps),
            files=top(ItemType.FILE, lim_files),
            web=top(ItemType.WEB, lim_web),
            total_apps=counts[ItemType.APP],
            total_files=counts[ItemType.FILE],
            total_web=counts[ItemType.WEB],
            elapsed_ms=elapsed_ms,
        )
