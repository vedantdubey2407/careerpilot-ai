"""Resume parser evaluation: field extraction accuracy and schema validity.

    python -m app.evaluation.resume_parsing            # rules only (no AI provider needed)
    python -m app.evaluation.resume_parsing --model    # rules + the configured AI model
    python -m app.evaluation.resume_parsing --model --delay 4   # pause between resumes (free-tier limits)

Dataset: evaluation/datasets/resume_parsing.json (8 synthetic resumes, labelled). Measures per field:
name, email, phone, location exact-ish matches; education institution / degree / year; experience
(title + company pairs), project names and canonical skills as precision / recall / F1.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from pathlib import Path

from app.integrations.llm import LLMNotConfiguredError
from app.services.resume import parsing
from app.services.resume.files import ExtractedDocument
from app.services.resume.schemas import ParseResult

DATASET = Path(__file__).resolve().parents[2] / "evaluation" / "datasets" / "resume_parsing.json"


def norm(s: str | None) -> str:
    return re.sub(r"[^a-z0-9+#]+", " ", (s or "").lower()).strip()


def tokens(s: str | None) -> set[str]:
    return set(norm(s).split())


def similar(a: str | None, b: str | None, threshold: float = 0.6) -> bool:
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return False
    return norm(a) in norm(b) or norm(b) in norm(a) or len(ta & tb) / len(ta | tb) >= threshold


_DEGREE_FORMS = {
    "bachelor of engineering": "be",
    "bachelor of technology": "btech",
    "master of technology": "mtech",
    "bachelor of science": "bsc",
    "master of science": "msc",
    "bachelor of computer applications": "bca",
    "master of computer applications": "mca",
}


def degree_key(s: str | None) -> str:
    """'M.Tech', 'Master of Technology (M.Tech)' and 'MTech' all compare equal."""
    n = norm(s)
    for full, short in _DEGREE_FORMS.items():
        if n.startswith(full):
            return short
    return n.replace(" ", "")


def prf(found: int, predicted: int, expected: int) -> dict:
    p = found / predicted if predicted else (1.0 if not expected else 0.0)
    r = found / expected if expected else 1.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0}


def score(pr: ParseResult, lab: dict) -> dict:
    res = pr.resume
    out: dict = {}
    out["name"] = norm(res.full_name) == norm(lab["full_name"])
    out["email"] = (res.email or "").lower() == lab["email"]
    out["phone"] = re.sub(r"\D", "", res.phone or "")[-10:] == lab["phone_digits"][-10:]
    out["location"] = norm(lab["location"]) in norm(res.location)

    edu_hits = deg_hits = year_hits = 0
    unused = list(res.education)
    for e in lab["education"]:
        same = [x for x in unused if similar(x.institution, e["institution"])]
        # Two degrees from one institution: pair by year first.
        cand = next((x for x in same if x.graduation_year == e["graduation_year"]), same[0] if same else None)
        if cand is None:
            continue
        unused.remove(cand)
        edu_hits += 1
        deg_hits += degree_key(cand.degree).startswith(degree_key(e["degree_prefix"]))
        year_hits += cand.graduation_year == e["graduation_year"]
    n_edu = len(lab["education"])
    out["education_institution"] = edu_hits / n_edu if n_edu else 1.0
    out["education_degree"] = deg_hits / n_edu if n_edu else 1.0
    out["education_year"] = year_hits / n_edu if n_edu else 1.0

    pairs = [(x.title, x.company) for x in res.experience]
    hit = sum(
        1 for e in lab["experience"] if any(similar(t, e["title"]) and similar(c, e["company"]) for t, c in pairs)
    )
    out["experience"] = prf(hit, len(pairs), len(lab["experience"]))
    names = [p.name for p in res.projects if p.name]
    hit = sum(1 for p in lab["projects"] if any(similar(n, p, 0.5) for n in names))
    out["projects"] = prf(hit, len(names), len(lab["projects"]))
    got = {s.skill for s in pr.skills}
    want = set(lab["skills"])
    out["skills"] = prf(len(got & want), len(got), len(want))
    out["_skills_missed"] = sorted(want - got)
    out["_skills_extra"] = sorted(got - want)
    return out


async def run(use_model: bool, delay: float = 0.0) -> str:
    items = json.loads(DATASET.read_text())["items"]
    original = parsing.get_llm_client
    if not use_model:

        def _no_llm():
            raise LLMNotConfiguredError("rules only")

        parsing.get_llm_client = _no_llm  # type: ignore[assignment]
    try:
        return await _run(items, use_model, delay)
    finally:
        parsing.get_llm_client = original  # type: ignore[assignment]


async def _run(items: list[dict], use_model: bool, delay: float) -> str:
    rows, valid, methods, misses = [], 0, [], []
    for i, it in enumerate(items):
        if i and delay:
            await asyncio.sleep(delay)
        doc = ExtractedDocument(kind="pdf", text=it["text"], page_count=1, method="text_layer")
        try:
            pr = await parsing.parse_document(doc)
            ParseResult.model_validate(pr.model_dump())
        except Exception as exc:  # noqa: BLE001 - an invalid result counts against schema validity
            misses.append(f"{it['id']}: failed ({type(exc).__name__})")
            continue
        valid += 1
        methods.append(pr.method)
        s = score(pr, it["labels"])
        rows.append(s)
        if s["_skills_missed"] or not s["name"] or s["experience"]["recall"] < 1:
            misses.append(
                f"{it['id']}: name={'ok' if s['name'] else repr(pr.resume.full_name)}, "
                f"experience recall {s['experience']['recall']}, skills missed {s['_skills_missed'] or '-'}"
                + (f", extra {s['_skills_extra']}" if s["_skills_extra"] else "")
            )

    def mean(key: str, sub: str | None = None) -> float:
        vals = [(r[key][sub] if sub else float(r[key])) for r in rows]
        return round(sum(vals) / len(vals), 3) if vals else 0.0

    label = "rules + " + ("model" if use_model else "no model")
    lines = [
        f"Resume parsing: {len(items)} labelled synthetic resumes ({label}; methods used: "
        f"{', '.join(sorted(set(methods))) or '-'})",
        "",
        f"Schema validity: {valid}/{len(items)}",
        "",
        "| Field | Accuracy |",
        "|---|---|",
        *(f"| {k} | {mean(k)} |" for k in ("name", "email", "phone", "location")),
        *(
            f"| {k.replace('_', ' ')} | {mean(k)} |"
            for k in ("education_institution", "education_degree", "education_year")
        ),
        "",
        "| List field | Precision | Recall | F1 |",
        "|---|---|---|---|",
        *(
            f"| {k} | {mean(k, 'precision')} | {mean(k, 'recall')} | {mean(k, 'f1')} |"
            for k in ("experience", "projects", "skills")
        ),
    ]
    if misses:
        lines += ["", "Misses:", *(f"- {m}" for m in misses)]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", action="store_true", help="also use the configured AI model")
    ap.add_argument("--delay", type=float, default=0.0, help="seconds between resumes")
    a = ap.parse_args()
    print(asyncio.run(run(a.model, a.delay)))


if __name__ == "__main__":
    main()
