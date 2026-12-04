import math

import pytest

from app.evaluation.metrics import mrr, ndcg_at_k, precision_at_k, recall_at_k


def test_metrics_on_known_ranking():
    ranked = ["a", "x", "b", "y"]
    rel = {"a": 2, "b": 1, "c": 1}
    assert precision_at_k(ranked, rel, 2) == 0.5
    assert recall_at_k(ranked, rel, 4) == 2 / 3
    assert mrr(["x", "b"], rel) == 0.5
    ideal = 3 + 1 / math.log2(3) + 1 / math.log2(4)
    got = 3 + 1 / math.log2(4)
    assert abs(ndcg_at_k(ranked, rel, 4) - got / ideal) < 1e-9
    assert ndcg_at_k(["a", "b", "c"], rel, 3) == 1.0
    assert mrr(["x"], rel) == 0.0 and recall_at_k([], {}, 3) == 0.0


@pytest.mark.asyncio
async def test_recommendation_ranking_regression():
    """The bundled persona set must keep ranking well with the lexical embedder (the CI configuration)."""
    import json

    from app.evaluation.recommendation import DEFAULT_DATASET, evaluate_weights, score_pairs, weight_grid
    from app.services.matching.scorer import Weights

    data = json.loads(DEFAULT_DATASET.read_text())
    pairs = await score_pairs(data)
    full = evaluate_weights(pairs, data, Weights().as_dict(), 5)
    skills_only = evaluate_weights(pairs, data, {**dict.fromkeys(Weights().as_dict(), 0.0), "skills": 1.0}, 5)
    assert full["NDCG@k"] >= 0.90
    assert full["MRR"] == 1.0  # every persona's top match is one they'd want
    assert full["NDCG@k"] > skills_only["NDCG@k"]
    grid = list(weight_grid())
    assert len(grid) == 3876 and all(abs(sum(w.values()) - 1) < 1e-9 for w in grid)
