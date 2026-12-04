import math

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
