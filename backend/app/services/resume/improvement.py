"""LLM-assisted rewriting with an integrity guard.

The model may rephrase and restructure. It may not add facts. After every rewrite, deterministic
checks reject output that:
- contains a number that isn't in the original text (no invented metrics),
- names a technology or skill the candidate's resume never mentions,
- contains bracketed placeholders like "[X%]" for the user to fill in with made-up figures.
A rejected rewrite gets one retry with the violations explained; if it fails again, the user is
told the rewrite was blocked and why. Nothing unverified is returned as a suggestion.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from app.integrations.llm import LLMOutputError, get_llm_client, untrusted_block
from app.services.resume.grounding import Grounder
from app.services.skills.taxonomy import get_taxonomy

Kind = Literal["bullet", "summary", "project_description"]


class Rewrite(BaseModel):
    rewritten: str = Field(min_length=3, max_length=1500)
    what_changed: str = Field(max_length=400, description="one sentence on what was improved")
    suggestion_for_user: str | None = Field(
        None,
        max_length=300,
        description="optional: a fact the user could add if true (e.g. a metric), phrased as a question",
    )


class GuardResult(BaseModel):
    passed: bool
    issues: list[str]


class ImprovementOut(BaseModel):
    kind: Kind
    original: str
    improved: str | None
    what_changed: str | None
    suggestion_for_user: str | None
    guard: GuardResult
    model: str | None


_PLACEHOLDER = re.compile(r"\[[^\]]{0,30}\]|\bX+%|\bN\b users|\bXX\b")

SYSTEM = """You improve resume text for a job seeker.
Hard rules, never broken:
- Only rephrase what the original says. Never add numbers, metrics, percentages, team sizes, durations,
  tools, technologies, employers or outcomes that are not in the original text or the candidate's resume.
- Never use placeholders like [X%] or "N users".
- If a measurable result would help but none is given, keep the bullet honest and put a question for the
  user in `suggestion_for_user` (for example: "Roughly how many requests per day did the APIs serve?").
Style: start with a strong past-tense action verb, keep it to one sentence of 12–28 words, plain English,
no buzzwords, no first person."""

SUMMARY_SYSTEM = """You write a 2–3 sentence professional summary for a resume.
Hard rules: use only facts present in the resume (degree, skills, projects, experience). No invented
numbers, years of experience, employers, tools or achievements. No buzzwords ("passionate", "hard-working").
Plain, specific, third-person-implied (no "I")."""


def check_integrity(original: str, rewritten: str, resume_text: str) -> GuardResult:
    issues: list[str] = []
    src = Grounder(original + "\n" + resume_text)
    if not Grounder(original).numbers_ok(rewritten):
        nums = re.findall(r"\d+(?:[.,]\d+)?", rewritten.replace(",", ""))
        new = [n for n in nums if n not in Grounder(original).digits]
        issues.append(f"Adds numbers that aren't in the original: {', '.join(new)}.")
    tax = get_taxonomy()
    resume_skills = {m.name for m in tax.find(resume_text + "\n" + original, skills_section=True)}
    new_skills = sorted({tax.display(m.name) for m in tax.find(rewritten) if m.name not in resume_skills})
    if new_skills:
        issues.append(f"Mentions skills your resume doesn't: {', '.join(new_skills)}.")
    if _PLACEHOLDER.search(rewritten):
        issues.append("Contains placeholders to be filled with figures.")
    # Proper nouns (capitalised words mid-sentence) that never appear anywhere in the resume.
    caps = {w for w in re.findall(r"(?<!^)(?<![.!?]\s)\b[A-Z][a-zA-Z0-9]{2,}\b", rewritten)}
    unknown_caps = sorted(w for w in caps if not src.phrase(w) and not tax.normalize(w))
    if unknown_caps:
        issues.append(f"Introduces names not found in your resume: {', '.join(unknown_caps[:5])}.")
    return GuardResult(passed=not issues, issues=issues)


async def improve_text(kind: Kind, text: str, resume_text: str, target_role: str | None = None) -> ImprovementOut:
    client = get_llm_client()
    role = f"Target role: {target_role}.\n" if target_role else ""
    if kind == "summary":
        system = SUMMARY_SYSTEM
        user = f"{role}Current summary (may be empty): {text or '(none)'}\n\n{untrusted_block('resume', resume_text)}"
    else:
        system = SYSTEM
        what = "resume bullet" if kind == "bullet" else "project description"
        user = (
            f"{role}Rewrite this {what}.\n{untrusted_block('original', text, 2000)}\n\n"
            f"For context only (do not copy facts from here into the bullet unless they are about this same item):\n"
            f"{untrusted_block('resume', resume_text, 12000)}"
        )
    messages_user = user
    last_guard = GuardResult(passed=False, issues=[])
    model = None
    for attempt in range(2):
        try:
            res = await client.complete_json(
                feature="resume_improve", system=system, user=messages_user, schema=Rewrite, temperature=0.4
            )
        except LLMOutputError:
            if attempt == 1:
                raise
            continue
        model = res.usage.model
        rw = res.data
        guard = check_integrity(text if kind != "summary" else "", rw.rewritten, resume_text)
        if guard.passed:
            return ImprovementOut(
                kind=kind,
                original=text,
                improved=rw.rewritten.strip(),
                what_changed=rw.what_changed,
                suggestion_for_user=rw.suggestion_for_user,
                guard=guard,
                model=model,
            )
        last_guard = guard
        messages_user = (
            f"{user}\n\nYour previous rewrite was rejected because: {' '.join(guard.issues)} "
            "Rewrite again using only facts from the original."
        )
    return ImprovementOut(
        kind=kind,
        original=text,
        improved=None,
        what_changed=None,
        suggestion_for_user=None,
        guard=last_guard,
        model=model,
    )
