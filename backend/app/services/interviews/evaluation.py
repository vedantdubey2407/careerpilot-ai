"""Answer evaluation against a fixed rubric.

Six criteria, each scored 1–5 with a written reason, or left unscored when it doesn't apply (technical
correctness for a behavioural answer, say). HR and behavioural answers are marked subjective: the scores are
judgements about clarity and evidence, not right or wrong. The improved answer goes through the same
integrity check as resume rewrites: it may restructure what the user said, but if it adds numbers, skills or
names that aren't in their answer or resume it is withheld and the reasons are shown.

Without an AI provider only basic checks run (length, structure, whether the asked-about skill comes up),
and nothing is scored.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from app.integrations.llm import LLMError, get_llm_client, untrusted_block
from app.models.enums import QuestionCategory as C
from app.services.resume.improvement import check_integrity
from app.services.skills.taxonomy import get_taxonomy

CRITERIA = ("technical_correctness", "conceptual_understanding", "clarity", "relevance", "depth", "communication")
LABEL = {
    "technical_correctness": "Technical correctness",
    "conceptual_understanding": "Conceptual understanding",
    "clarity": "Clarity",
    "relevance": "Relevance",
    "depth": "Depth",
    "communication": "Communication",
}
ALWAYS = ("clarity", "relevance", "communication")
SUBJECTIVE = {C.hr, C.behavioral}
MIN_WORDS = 12
METHOD_AI = "ai_rubric"
METHOD_BASIC = "basic_checks"


class Criterion(BaseModel):
    score: int | None = Field(default=None, ge=1, le=5)
    reason: str = Field(min_length=3, max_length=500)


class Rubric(BaseModel):
    technical_correctness: Criterion
    conceptual_understanding: Criterion
    clarity: Criterion
    relevance: Criterion
    depth: Criterion
    communication: Criterion
    strengths: list[str] = Field(default_factory=list, max_length=4)
    improvements: list[str] = Field(default_factory=list, max_length=4)
    feedback: str = Field(min_length=10, max_length=1500)
    improved_answer: str = Field(default="", max_length=3000)


SYSTEM = (
    "You are an interview coach scoring one answer in a mock interview. Score each criterion 1-5 (1 = missing "
    "or wrong, 3 = adequate, 5 = excellent) and give a one-sentence reason quoting or pointing at the answer. "
    "Use null for a criterion that doesn't apply (technical correctness and conceptual understanding for HR or "
    "behavioural questions), with the reason 'Not applicable'. For HR and behavioural answers there is no single "
    "right answer: judge structure, specifics and relevance, and say so. For technical answers, name any "
    "incorrect statement plainly.\n"
    "Then write feedback, up to four strengths and up to four improvements, and an improved answer that keeps "
    "to what the candidate actually said or what their resume states. Do not add numbers, results, tools, "
    "employers or projects they didn't mention; where a specific detail would help, tell them to add their own "
    "in the improvements instead of making one up."
)


def words(text: str) -> int:
    return len(re.findall(r"\w+", text))


def average(scores: dict) -> float | None:
    vals = [v["score"] for v in scores.values() if v.get("score") is not None]
    return round(sum(vals) / len(vals), 1) if vals else None


def basic_checks(category: C, question: str, about: str | None, answer: str) -> dict:
    n = words(answer)
    notes, strengths = [], []
    if n < 40:
        notes.append(f"It's short ({n} words). Most interview answers need 60–200 words to show reasoning.")
    elif n > 350:
        notes.append(f"It's long ({n} words). Lead with the main point, then support it.")
    else:
        strengths.append(f"Reasonable length ({n} words).")
    low = answer.lower()
    if category in SUBJECTIVE:
        parts = {
            "situation": r"\b(when|while|during|at the time|situation)\b",
            "action": r"\b(i (did|decided|built|wrote|asked|led|spoke|started|changed|set up|fixed))\b",
            "result": r"\b(result|outcome|so that|which meant|in the end|learned|learnt)\b",
        }
        missing = [k for k, p in parts.items() if not re.search(p, low)]
        if missing:
            notes.append(f"Consider the STAR structure; this seems to be missing the {', '.join(missing)}.")
        else:
            strengths.append("Covers the situation, what you did and the result.")
    if category == C.technical and about:
        tax = get_taxonomy()
        if about not in {m.name for m in tax.find(answer)} and tax.display(about).lower() not in low:
            notes.append(f"The answer never mentions {tax.display(about)}, which the question is about.")
    return {
        "method": METHOD_BASIC,
        "scores": {},
        "average": None,
        "strengths": strengths,
        "improvements": notes,
        "feedback": "Basic checks only: no AI provider is configured, so the answer wasn't scored.",
        "improved_answer": None,
        "improved_answer_withheld": [],
        "subjective": category in SUBJECTIVE,
    }


def _clean_scores(r: Rubric, category: C) -> tuple[dict, list[str]]:
    out, problems = {}, []
    for c in CRITERIA:
        crit: Criterion = getattr(r, c)
        score = crit.score
        if category in SUBJECTIVE and c in ("technical_correctness", "conceptual_understanding"):
            score = None
        if score is None and c in ALWAYS:
            problems.append(f"{LABEL[c]} wasn't scored")
        out[c] = {"score": score, "reason": crit.reason.strip() if score is not None else "Not applicable"}
    return out, problems


async def evaluate(category: C, question: str, about: str | None, answer: str, resume_text: str) -> dict:
    if words(answer) < MIN_WORDS:
        return {
            **basic_checks(category, question, about, answer),
            "feedback": f"Too short to evaluate ({words(answer)} words). "
            "Answer as you would out loud, in full sentences.",
        }
    try:
        client = get_llm_client()
    except LLMError:
        return basic_checks(category, question, about, answer)
    user = (
        f"Question category: {category.value}.\nQuestion: {question}\n\n"
        + untrusted_block("candidate answer", answer, 6000)
        + "\n\n"
        + untrusted_block("resume", resume_text, 6000)
    )
    try:
        res = await client.complete_json(
            feature="interview_evaluation", system=SYSTEM, user=user, schema=Rubric, temperature=0.2
        )
    except LLMError as exc:
        out = basic_checks(category, question, about, answer)
        out["feedback"] = (
            f"The AI evaluation failed ({type(exc).__name__}), so only basic checks are shown. Try again later."
        )
        return out
    r = res.data
    scores, problems = _clean_scores(r, category)
    if problems:
        # A rubric missing its core criteria isn't trustworthy: fall back rather than show partial scores.
        out = basic_checks(category, question, about, answer)
        out["feedback"] = "The AI's scoring was incomplete, so only basic checks are shown."
        return out
    improved, withheld = r.improved_answer.strip() or None, []
    if improved:
        guard = check_integrity(answer, improved, resume_text + "\n" + question)
        if not guard.passed:
            improved, withheld = None, guard.issues
    return {
        "method": METHOD_AI,
        "model": res.usage.model,
        "scores": scores,
        "average": average(scores),
        "strengths": [s.strip() for s in r.strengths if s.strip()],
        "improvements": [s.strip() for s in r.improvements if s.strip()],
        "feedback": r.feedback.strip(),
        "improved_answer": improved,
        "improved_answer_withheld": withheld,
        "subjective": category in SUBJECTIVE,
    }
