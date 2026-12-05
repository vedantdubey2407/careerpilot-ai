"""Evaluate recommendation ranking on labelled persona × posting pairs.

    python -m app.evaluation.recommendation [--dataset evaluation/datasets/recommendation_relevance.json]
                                            [--k 5] [--tune]

Runs offline (no database): it builds the bundled sample postings with the same normaliser as ingestion,
builds each persona through the production feature builder, embeds both sides with the configured
EMBEDDING_PROVIDER, and ranks all postings with the production scorer.

Compares the full weighted score with single-signal baselines. `--tune` grid-searches the five weights
(step 0.05) with leave-one-persona-out cross-validation, so the reported tuned score is measured on
personas the weights weren't chosen on. With six personas this is a sanity check, not a reason to
change production weights: record results in docs/EVALUATION.md.
"""

from __future__ import annotations

import argparse
import asyncio
import itertools
import json
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from statistics import mean

import httpx

from app.config import get_settings
from app.evaluation.metrics import mrr, ndcg_at_k, precision_at_k, recall_at_k
from app.integrations.jobs.demo import DemoProvider
from app.models import CandidateProfile, CandidateSkill, Skill, UserProfile
from app.models.enums import ExperienceLevel
from app.services.embedding_service import get_embedder, job_embedding_text
from app.services.jobs.normalize import normalize
from app.services.matching.features import candidate_embedding_text, candidate_features
from app.services.matching.scorer import JobFeatures, JobSkillIn, Weights, match
from app.services.skills.taxonomy import get_taxonomy

COMPONENTS = ("skills", "experience", "semantic", "location", "preference")
DEFAULT_DATASET = Path(__file__).resolve().parents[2] / "evaluation" / "datasets" / "recommendation_relevance.json"


@dataclass
class Pair:
    persona: str
    job_id: str
    components: dict[str, float | None]


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


async def load_jobs() -> list[tuple[str, JobFeatures, str]]:
    tax = get_taxonomy()
    async with httpx.AsyncClient() as client:
        res = await DemoProvider().fetch(client, "sample")
    out = []
    for raw in res.jobs:
        n = normalize(raw)
        skills = [JobSkillIn(name, tax.display(name), imp) for name, imp in n.skills.items()]
        jf = JobFeatures(
            title=n.title,
            company=n.company,
            location=n.location,
            country=n.country,
            work_mode=n.work_mode,
            employment_type=n.employment_type,
            experience_level=n.experience_level,
            min_years=n.min_years,
            max_years=n.max_years,
            skills=skills,
            description=n.description,
        )
        text = job_embedding_text(n.title, n.company, n.location, [s.display for s in skills], n.description)
        out.append((n.external_id, jf, text))
    return out


def build_persona(p: dict) -> tuple[UserProfile, CandidateProfile, list[CandidateSkill]]:
    tax = get_taxonomy()
    pr = p["preferences"]
    prefs = UserProfile(
        target_roles=pr.get("target_roles", []),
        preferred_locations=pr.get("preferred_locations", []),
        work_modes=pr.get("work_modes", []),
        employment_types=pr.get("employment_types", []),
        experience_level=ExperienceLevel(pr.get("experience_level", "unknown")),
        location=p["profile"].get("location"),
    )
    prof = CandidateProfile(
        location=p["profile"].get("location"),
        summary=p["profile"].get("summary"),
        education=p["profile"].get("education", []),
        experience=p["profile"].get("experience", []),
        projects=p["profile"].get("projects", []),
    )
    skills = []
    for raw in p["skills"]:
        canon = tax.normalize(raw)
        name = canon or raw.lower()
        skills.append(
            CandidateSkill(
                skill=Skill(name=name, display_name=tax.display(canon) if canon else raw),
                evidence=[{"section": "user"}],
                source="user",
                level="not_assessed",
            )
        )
    return prefs, prof, skills


async def score_pairs(data: dict) -> list[Pair]:
    s = get_settings()
    emb = get_embedder()
    jobs = await load_jobs()
    job_vecs = await emb.embed([t for _, _, t in jobs])
    today = date.fromisoformat(data["as_of"])
    floor, ceil = (
        (s.MATCH_SEMANTIC_FLOOR, s.MATCH_SEMANTIC_CEIL)
        if emb.semantic
        else (s.MATCH_SEMANTIC_FLOOR_LEXICAL, s.MATCH_SEMANTIC_CEIL_LEXICAL)
    )
    pairs: list[Pair] = []
    for p in data["personas"]:
        prefs, prof, skills = build_persona(p)
        feats, _ = candidate_features(prefs, prof, skills, today=today)
        cvec = (await emb.embed([candidate_embedding_text(prefs, prof, skills)]))[0]
        for (jid, jf, _), jv in zip(jobs, job_vecs, strict=True):
            r = match(
                feats,
                jf,
                similarity=_cos(cvec, jv),
                weights=Weights(),
                semantic_floor=floor,
                semantic_ceil=ceil,
                lexical=not emb.semantic,
                caps=s.match_caps(),
            )
            pairs.append(Pair(p["id"], jid, {k: c.score for k, c in r.components.items()}))
    return pairs


def combine(comps: dict[str, float | None], w: dict[str, float]) -> float:
    avail = {k: w[k] for k in COMPONENTS if comps[k] is not None and w[k] > 0}
    tot = sum(avail.values())
    return sum(avail[k] * (comps[k] or 0.0) for k in avail) / tot if tot else 0.0


def rank(pairs: list[Pair], persona: str, w: dict[str, float]) -> list[str]:
    mine = [p for p in pairs if p.persona == persona]
    mine.sort(key=lambda p: (-combine(p.components, w), p.job_id))
    return [p.job_id for p in mine]


def metrics(ranked: list[str], rel: dict[str, int], k: int) -> dict[str, float]:
    binary = {j: g for j, g in rel.items() if g >= 2}  # "would want to see it"
    return {
        "P@k": precision_at_k(ranked, binary, k),
        "R@k": recall_at_k(ranked, binary, k),
        "MRR": mrr(ranked, binary),
        "NDCG@k": ndcg_at_k(ranked, rel, k),
    }


def evaluate_weights(pairs: list[Pair], data: dict, w: dict[str, float], k: int, personas=None) -> dict[str, float]:
    rows = [
        metrics(rank(pairs, p["id"], w), p["relevance"], k)
        for p in data["personas"]
        if personas is None or p["id"] in personas
    ]
    return {m: mean(r[m] for r in rows) for m in rows[0]}


def weight_grid(step: float = 0.05):
    n = round(1 / step)
    for parts in itertools.product(range(1, n), repeat=4):
        last = n - sum(parts)
        if last >= 1:
            yield dict(zip(COMPONENTS, [x * step for x in (*parts, last)], strict=True))


def tune(pairs: list[Pair], data: dict, k: int) -> tuple[list[str], dict[str, float]]:
    default = Weights().as_dict()
    grid = list(weight_grid())
    ids = [p["id"] for p in data["personas"]]

    def best_on(personas: set[str]) -> dict[str, float]:
        def key(w):
            dist = sum(abs(w[c] - default[c]) for c in COMPONENTS)  # prefer weights near the defaults on ties
            return (round(evaluate_weights(pairs, data, w, k, personas)["NDCG@k"], 6), -dist)

        return max(grid, key=key)

    held: list[float] = []
    for pid in ids:
        w = best_on(set(ids) - {pid})
        held.append(evaluate_weights(pairs, data, w, k, {pid})["NDCG@k"])
    full = best_on(set(ids))
    lines = [
        "",
        f"Weight tuning (grid step 0.05, {len(grid)} combinations), leave-one-persona-out:",
        f"- NDCG@{k} with default weights: {evaluate_weights(pairs, data, default, k)['NDCG@k']:.3f}",
        f"- NDCG@{k} with weights tuned on the other personas (held-out mean): {mean(held):.3f}",
        "- Best weights on all personas (in-sample, optimistic): "
        + ", ".join(f"{c} {full[c]:.2f}" for c in COMPONENTS)
        + f" → NDCG@{k} {evaluate_weights(pairs, data, full, k)['NDCG@k']:.3f}",
    ]
    return lines, full


async def run(dataset: Path, k: int, do_tune: bool) -> str:
    data = json.loads(await asyncio.to_thread(dataset.read_text))
    pairs = await score_pairs(data)
    emb = get_embedder()
    methods = {
        "Full score (configured weights)": get_settings().match_weights().as_dict(),
        "Skills only": {c: 1.0 if c == "skills" else 0.0 for c in COMPONENTS},
        "Semantic only": {c: 1.0 if c == "semantic" else 0.0 for c in COMPONENTS},
        "Preference only": {c: 1.0 if c == "preference" else 0.0 for c in COMPONENTS},
        "Equal weights": {c: 0.2 for c in COMPONENTS},
    }
    out = [
        f"Dataset: `{dataset.name}` ({len(data['personas'])} personas × {len({p.job_id for p in pairs})} postings), "
        f"k={k}, embedding model: `{emb.model_id}`" + ("" if emb.semantic else " (lexical fallback, not semantic)"),
        "Relevant for P/R/MRR = grade ≥ 2; NDCG uses the 0–3 grades.",
        "",
        f"| Ranking | Precision@{k} | Recall@{k} | MRR | NDCG@{k} |",
        "|---|---|---|---|---|",
    ]
    for name, w in methods.items():
        m = evaluate_weights(pairs, data, w, k)
        out.append(f"| {name} | {m['P@k']:.3f} | {m['R@k']:.3f} | {m['MRR']:.3f} | {m['NDCG@k']:.3f} |")
    out += ["", "Per persona (full score): top 5"]
    w = methods["Full score (configured weights)"]
    for p in data["personas"]:
        r = rank(pairs, p["id"], w)
        m = metrics(r, p["relevance"], k)
        top = ", ".join(f"{j}({p['relevance'].get(j, 0)})" for j in r[:5])
        out.append(f"- {p['id']}: NDCG@{k} {m['NDCG@k']:.3f}. {top}")
    if do_tune:
        lines, _ = tune(pairs, data, k)
        out += lines
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    ap.add_argument("--k", type=int, default=5)
    ap.add_argument("--tune", action="store_true")
    a = ap.parse_args()
    print(asyncio.run(run(a.dataset, a.k, a.tune)))


if __name__ == "__main__":
    main()
