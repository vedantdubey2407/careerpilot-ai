"""Interview questions: grounded templates, optionally rewritten by the AI and validated.

Every question records where it came from (`source`: template | ai) and what it is about (a project or role
from the resume, a skill, the posting). Resume and project questions only name items that are actually on
the resume; technical questions only name skills from the posting, the role baseline or the user's profile.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from app.integrations.llm import get_llm_client, untrusted_block
from app.models import Job
from app.models.enums import QuestionCategory as C
from app.models.enums import SkillImportance
from app.services.candidate_context import CandidateContext
from app.services.resume.grounding import Grounder
from app.services.skills.taxonomy import get_taxonomy

HR = [
    "Tell me about yourself and what you're looking for in your next role.",
    "Why are you interested in {target}?",
    "What kind of team and work environment helps you do your best work?",
    "Where would you like to be in two or three years, and how does this role fit?",
]
BEHAVIORAL = [
    "Tell me about a time you had to learn a new technology quickly. How did you approach it?",
    "Describe a disagreement with a teammate. What happened and how did you resolve it?",
    "Tell me about a project that didn't go as planned. What did you do, and what did you learn?",
    "Describe a time you had a tight deadline. How did you decide what to do first?",
    "Tell me about feedback you received that changed how you work.",
]
TECHNICAL = {
    "python": "In Python, what's the difference between a list and a tuple, and when does that choice matter?",
    "sql": "How would you find the second-highest salary in a table with SQL, and what changes if there are ties?",
    "postgresql": "A PostgreSQL query got slow as the table grew. How would you investigate and fix it?",
    "rest apis": "How do you design a REST endpoint so retrying a request doesn't create duplicates?",
    "docker": "What's the difference between a Docker image and a container, and why does layer order matter?",
    "git": "When would you use git rebase instead of git merge, and what's the risk?",
    "data structures": "When would you choose a hash map over a balanced tree, and what are the trade-offs?",
    "algorithms": "How would you detect a cycle in a linked list, and what is the time and space complexity?",
    "object-oriented programming": "Explain composition versus inheritance with an example from code you've written.",
    "system design": "How would you design a URL shortener? Walk through the API, storage and how it scales.",
    "fastapi": "How do dependencies work in FastAPI, and how would you use them for authentication?",
    "django": "How does the Django ORM decide when to hit the database, and how do you avoid N+1 queries?",
    "react": "When does a React component re-render, and how would you stop unnecessary re-renders?",
    "javascript": "Explain the JavaScript event loop and what happens when you await a promise.",
    "redis": "How would you use Redis as a cache, and how do you keep it consistent with the database?",
    "machine learning": "How do you tell whether a model is overfitting, and what would you try first to fix it?",
    "deep learning": "Why do we use non-linear activation functions, and what happens without them?",
    "pandas": "How would you clean a dataset with missing values and duplicate rows in pandas?",
    "kubernetes": "What problem does a Kubernetes Deployment solve compared with running containers by hand?",
    "aws": "How would you deploy a small web API on AWS, and what would you watch for cost-wise?",
    "microservices": "When would you split a service into microservices, and when would you keep a monolith?",
    "kafka": "What guarantees does Kafka give about message order, and how do consumer groups work?",
    "authentication": "How would you store passwords and manage sessions or tokens securely?",
    "large language models": "How would you stop an LLM feature from making up facts in its answers?",
    "rag": "How would you measure whether a retrieval-augmented system is retrieving the right passages?",
}
TECH_FALLBACK = "How have you used {skill}, and what's one thing that's easy to get wrong with it?"
CATEGORY_LABEL = {
    C.technical: "Technical",
    C.hr: "HR",
    C.behavioral: "Behavioral",
    C.resume: "Resume",
    C.project: "Project",
    C.job_specific: "Job description",
}
DEFAULT_MIX = [C.hr, C.project, C.technical, C.behavioral, C.technical, C.job_specific, C.resume, C.technical]


@dataclass
class Draft:
    category: C
    question: str
    about: str | None = None
    source: str = "template"
    extra: dict = field(default_factory=dict)


@dataclass
class Target:
    label: str  # "Backend developer" or "Backend Engineer at Acme"
    role: str
    job: Job | None = None
    skills: list[str] = field(default_factory=list)  # canonical names, most important first


def _first(items, i):
    return items[i % len(items)] if items else None


def templates(target: Target, ctx: CandidateContext, mix: list[C]) -> list[Draft]:
    tax = get_taxonomy()
    projects = [p for p in ctx.projects() if p.get("name")]
    roles = [e for e in ctx.experience() if e.get("title")]
    mine = {tax.normalize(s) for s in ctx.skills}
    # Technical questions: posting/role skills the user has first (they'll be asked), then gaps.
    tech = sorted(target.skills, key=lambda s: s not in mine)
    counters: dict[C, int] = {}
    out: list[Draft] = []
    for cat in mix:
        i = counters.get(cat, 0)
        counters[cat] = i + 1
        if cat == C.hr:
            q = _first(HR, i).format(
                target=f"this role at {target.job.company}" if target.job else f"{target.role} roles"
            )
            out.append(Draft(cat, q))
        elif cat == C.behavioral:
            out.append(Draft(cat, _first(BEHAVIORAL, i)))
        elif cat == C.project and projects:
            p = _first(projects, i)
            tech_used = [str(t) for t in (p.get("technologies") or [])][:2]
            why = f" Why did you choose {' and '.join(tech_used)}," if tech_used else " What were the main decisions,"
            out.append(Draft(cat, f"Walk me through {p['name']}.{why} and what would you change now?", p["name"]))
        elif cat == C.resume and roles:
            e = _first(roles, i)
            where = f"{e['title']} at {e['company']}" if e.get("company") else e["title"]
            out.append(
                Draft(
                    cat,
                    f"In your time as {where}, what was the hardest problem you worked on, and how did you solve it?",
                    where,
                )
            )
        elif cat == C.job_specific and target.job:
            req = [tax.display(s) for s in target.skills[:3]]
            ask = f"This role asks for {', '.join(req)}. " if req else ""
            out.append(
                Draft(
                    cat,
                    f"{ask}Which parts of this role at {target.job.company} match your experience best, "
                    "and where would you need to ramp up?",
                )
            )
        elif cat in (C.technical, C.job_specific, C.project, C.resume):
            # Fall back to a technical question when the resume or posting can't support the category.
            used = {d.about for d in out}
            skill = next((s for s in tech if s not in used), None)
            if skill is None:
                out.append(Draft(C.behavioral, _first(BEHAVIORAL, counters.get(C.behavioral, 0))))
                counters[C.behavioral] = counters.get(C.behavioral, 0) + 1
                continue
            q = TECHNICAL.get(skill) or TECH_FALLBACK.format(skill=tax.display(skill))
            out.append(Draft(C.technical, q, skill, extra={"on_profile": skill in mine}))
    # No duplicates.
    seen, uniq = set(), []
    for d in out:
        if d.question not in seen:
            seen.add(d.question)
            uniq.append(d)
    return uniq


# ---------------------------------------------------------------- AI rewrite
class AIQuestion(BaseModel):
    category: str
    question: str = Field(min_length=15, max_length=400)
    about: str | None = Field(default=None, max_length=200)


class AIQuestions(BaseModel):
    questions: list[AIQuestion]


SYSTEM = (
    "You write interview questions for a mock interview. Write exactly the number of questions asked for, in "
    "the categories asked for, in the same order. Rules:\n"
    "- Project and resume questions must be about a project or role named in the candidate's resume; put its "
    "name in 'about', spelled as in the resume.\n"
    "- Technical questions must test one of the listed skills; put the skill in 'about'.\n"
    "- Job description questions must be about the posting's actual requirements.\n"
    "- Never assume facts the resume doesn't state (no invented numbers, employers, or results).\n"
    "- One question each; clear and specific; no multi-part lists of more than two parts."
)


def validate(q: AIQuestion, want: C, target: Target, ctx: CandidateContext, src: Grounder) -> str | None:
    if q.category != want.value:
        return "wrong category"
    text = q.question.strip()
    if len(text.split()) < 5:
        return "too short"
    allowed_numbers = Grounder(ctx.resume_text + "\n" + (target.job.description if target.job else ""))
    if not allowed_numbers.numbers_ok(text):
        return "uses numbers not in the resume or posting"
    tax = get_taxonomy()
    if want in (C.project, C.resume):
        if not q.about or not src.phrase(q.about):
            return "names something that isn't on the resume"
    if want == C.technical:
        found = {m.name for m in tax.find(text)} | ({tax.normalize(q.about)} if q.about else set())
        allowed = set(target.skills) | {tax.normalize(s) for s in ctx.skills}
        if not found & allowed:
            return "doesn't test a skill from the posting, role or profile"
    return None


async def ai_questions(target: Target, ctx: CandidateContext, mix: list[C]) -> tuple[list[Draft | None], list[str]]:
    tax = get_taxonomy()
    skills = ", ".join(tax.display(s) for s in target.skills[:12]) or "none listed"
    projects = ", ".join(str(p.get("name")) for p in ctx.projects() if p.get("name")) or "none"
    asked = "\n".join(f"{i + 1}. {c.value}" for i, c in enumerate(mix))
    job = untrusted_block("job posting", target.job.description, 6000) if target.job else "No specific posting."
    user = (
        f"Target: {target.label}.\nSkills to draw technical questions from: {skills}.\n"
        f"Projects on the resume: {projects}.\n"
        f"Write {len(mix)} questions in these categories, in order:\n{asked}\n\n{job}\n\n"
        + untrusted_block("resume", ctx.resume_text, 8000)
    )
    res = await get_llm_client().complete_json(
        feature="interview_questions", system=SYSTEM, user=user, schema=AIQuestions, temperature=0.5
    )
    src = Grounder(ctx.resume_text)
    out: list[Draft | None] = []
    notes: list[str] = []
    for i, want in enumerate(mix):
        q = res.data.questions[i] if i < len(res.data.questions) else None
        if q is None:
            out.append(None)
            continue
        why = validate(q, want, target, ctx, src)
        if why:
            notes.append(f"Question {i + 1}: {why}")
            out.append(None)
        else:
            about = q.about
            if want == C.technical and about:
                about = tax.normalize(about) or about
            out.append(Draft(want, re.sub(r"\s+", " ", q.question.strip()), about, "ai"))
    return out, notes


def importance_order(job: Job) -> list[str]:
    rank = {SkillImportance.required: 0, SkillImportance.preferred: 1, SkillImportance.mentioned: 2}
    return [js.skill.name for js in sorted(job.skills, key=lambda js: rank[js.importance])]
