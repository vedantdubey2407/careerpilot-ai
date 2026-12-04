"""Ranking metrics. `relevance` maps item id -> graded relevance (0 = not relevant)."""

from __future__ import annotations

import math


def precision_at_k(ranked: list[str], relevance: dict[str, int], k: int) -> float:
    top = ranked[:k]
    return sum(1 for r in top if relevance.get(r, 0) > 0) / k if k else 0.0


def recall_at_k(ranked: list[str], relevance: dict[str, int], k: int) -> float:
    rel = {i for i, g in relevance.items() if g > 0}
    return len(rel & set(ranked[:k])) / len(rel) if rel else 0.0


def mrr(ranked: list[str], relevance: dict[str, int]) -> float:
    for i, r in enumerate(ranked, 1):
        if relevance.get(r, 0) > 0:
            return 1.0 / i
    return 0.0


def ndcg_at_k(ranked: list[str], relevance: dict[str, int], k: int) -> float:
    def dcg(gains: list[int]) -> float:
        return sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(gains))

    actual = dcg([relevance.get(r, 0) for r in ranked[:k]])
    ideal = dcg(sorted(relevance.values(), reverse=True)[:k])
    return actual / ideal if ideal else 0.0
