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


def test_faithfulness_metric():
    from app.evaluation.rag import faithfulness

    sources = [
        {"id": "S1", "snippet": "Backend Engineering Intern at Quillstack Labs. Built 6 REST APIs in FastAPI."},
        {"id": "S2", "snippet": "B.E. in Computer Science, CGPA 8.4/10"},
    ]
    good = "You interned at Quillstack Labs building REST APIs in FastAPI [S1]. Your CGPA is 8.4 [S2]."
    m = faithfulness(good, sources)
    assert m["citation_validity"] == 1.0 and m["cited_support"] == 1.0 and m["unsupported_numbers"] == 0
    bad = "You led a team of 12 at Google [S1]. You won a Turing Award [S5]."
    m = faithfulness(bad, sources)
    assert m["citation_validity"] == 0.5 and m["cited_support"] == 0.0 and m["unsupported_numbers"] >= 1


@pytest.mark.asyncio
async def test_rag_retrieval_regression(app):  # noqa: ARG001 - needs the test database
    """The bundled RAG set must keep retrieving the right passage (lexical embedder, as in CI)."""
    from app.evaluation import rag

    report = await rag.run(k=4, answers=False)
    row = next(line for line in report.splitlines() if line.startswith("| ") and line[2].isdigit())
    hit, mrr = (float(x) for x in row.strip("| ").split(" | ")[:2])
    assert hit >= 0.9 and mrr >= 0.8, report


def test_routing_eval_keyword_floor():
    import asyncio

    from app.evaluation.routing import run

    report = asyncio.run(run(False))
    row = next(line for line in report.splitlines() if line.startswith("| keyword"))
    exact = float(row.split("|")[2])
    assert exact >= 0.9, report


def test_resume_parsing_eval_floor():
    import asyncio

    from app.evaluation.resume_parsing import run

    report = asyncio.run(run(False))
    assert "Schema validity: 8/8" in report
    skills = next(line for line in report.splitlines() if line.startswith("| skills"))
    assert float(skills.split("|")[4]) >= 0.9, report
