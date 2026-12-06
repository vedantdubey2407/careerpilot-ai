"""Career documents: cover letters, summaries, outreach and follow-up drafts, interview introductions,
project descriptions.

Every draft is written from the user's resume plus the posting / tracker entry it is for, and then checked:
  errors   - numbers not in any source, skills neither on the resume nor in the posting, names that appear
             nowhere in the sources, unfilled placeholders, promises of availability or credentials
             the user didn't state;
  warnings - skills the posting asks for that aren't on the resume (fine to mention as interest, not as
             experience: the user should check the wording).
A draft with errors gets one rewrite with the errors listed; if it still fails it is saved marked
"needs review" with the problems shown, never silently. Users edit everything; edited drafts are marked.

Role-specific resumes are produced by the resume module (tailored versions, exported as PDF/DOCX); this
module covers the other documents and exports them too.
"""

from __future__ import annotations

import io
import re
import uuid
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.errors import AppError, NotFoundError, ServiceUnavailableError
from app.integrations.llm import LLMError, LLMNotConfiguredError, get_llm_client, untrusted_block
from app.models import Application, CareerDocument, Job
from app.models.enums import DocumentKind as K
from app.services import candidate_context
from app.services.resume.export import FONT_DIR
from app.services.resume.grounding import Grounder
from app.services.resume.improvement import _PLACEHOLDER
from app.services.skills.taxonomy import get_taxonomy

Tone = Literal["professional", "warm", "concise"]

SPEC: dict[K, dict] = {
    K.cover_letter: {
        "label": "Cover letter",
        "words": (220, 400),
        "needs": "target",
        "brief": "a cover letter for this posting: why this role, two or three pieces of evidence from "
        "the resume that match its requirements, a short close. Greeting and sign-off included.",
    },
    K.recruiter_outreach: {
        "label": "Recruiter message",
        "words": (50, 130),
        "needs": "target",
        "brief": "a short first message to a recruiter or hiring manager about this role, for "
        "LinkedIn or email: who the candidate is, one relevant piece of evidence, a clear ask.",
    },
    K.followup: {
        "label": "Follow-up message",
        "words": (50, 150),
        "needs": "application",
        "brief": "a polite follow-up about this application, based on its status and dates: reiterate "
        "interest, one relevant point, ask about next steps.",
    },
    K.interview_introduction: {
        "label": "Interview introduction",
        "words": (110, 200),
        "needs": None,
        "brief": "a spoken 60-90 second answer to 'Tell me about yourself' for this "
        "target: present, past (one or two highlights from the resume), why this role.",
    },
    K.professional_summary: {
        "label": "Professional summary",
        "words": (40, 90),
        "needs": None,
        "brief": "a resume summary in the third person without pronouns, 2-3 sentences.",
    },
    K.linkedin_summary: {
        "label": "LinkedIn About section",
        "words": (120, 300),
        "needs": None,
        "brief": "a LinkedIn About section in the first person: focus, what the candidate has "
        "built (from the resume), what they're looking for.",
    },
    K.project_description: {
        "label": "Project description",
        "words": (50, 130),
        "needs": "project",
        "brief": "a description of this one project for a portfolio or resume: the problem, "
        "what was built and with what, and the candidate's part. Only facts from the resume.",
    },
}

SYSTEM = (
    "You write career documents for a job seeker. Hard rules:\n"
    "- Use only facts from the resume and the context given. Never invent employers, titles, degrees, "
    "certifications, numbers, metrics, results, dates or tools.\n"
    "- Skills the posting asks for that the resume doesn't show may be mentioned only as something the "
    "candidate is keen to learn or work with, never as experience.\n"
    "- No placeholders like [Company] or XX%: if a detail is unknown, write around it.\n"
    "- Plain text. No markdown headings. Use the candidate's real name if given, otherwise no name.\n"
    "Return JSON with 'title' (short, for the user's list) and 'content' (the document)."
)

_PROMISES = re.compile(r"\b(guarantee|i am certified|certified in|available immediately|relocate)\b", re.I)


class Draft(BaseModel):
    title: str = Field(min_length=2, max_length=150)
    content: str = Field(min_length=20, max_length=6000)


def words(t: str) -> int:
    return len(re.findall(r"\w+", t))


def check(content: str, sources: str, resume_text: str, job_text: str, kind: K) -> dict:
    """Errors and warnings for a draft, against the material it was written from."""
    tax = get_taxonomy()
    src = Grounder(sources)
    errors, warnings = [], []
    new_numbers = sorted({n for n in re.findall(r"\d+(?:[.,]\d+)?", content.replace(",", "")) if n not in src.digits})
    if new_numbers:
        errors.append(f"Numbers that aren't in your resume or the posting: {', '.join(new_numbers)}.")
    resume_sk = {m.name for m in tax.find(resume_text, skills_section=True)}
    job_sk = {m.name for m in tax.find(job_text)}
    mentioned = {m.name for m in tax.find(content)}
    unknown = sorted(tax.display(s) for s in mentioned - resume_sk - job_sk)
    if unknown:
        errors.append(f"Skills that are in neither your resume nor the posting: {', '.join(unknown)}.")
    from_job = sorted(tax.display(s) for s in (mentioned & job_sk) - resume_sk)
    if from_job:
        warnings.append(
            f"Mentions {', '.join(from_job)} from the posting, which your resume doesn't show. Make sure it reads "
            "as interest, not experience."
        )
    if _PLACEHOLDER.search(content):
        errors.append("Has placeholders to fill in.")
    caps = set(re.findall(r"(?<!^)(?<![.!?]\s)(?<!\n)\b[A-Z][a-zA-Z0-9&]{2,}\b", content))
    unknown_caps = sorted(w for w in caps if not src.phrase(w) and not tax.normalize(w) and w.lower() not in _COMMON)
    if unknown_caps:
        errors.append(f"Names that appear nowhere in your resume or the posting: {', '.join(unknown_caps[:6])}.")
    if _PROMISES.search(content) and not _PROMISES.search(sources):
        errors.append("Makes a promise or claim (availability, certification, relocation) you haven't stated.")
    lo, hi = SPEC[kind]["words"]
    n = words(content)
    if n > hi * 1.3:
        warnings.append(f"Long for this kind of document ({n} words; aim for {lo}-{hi}).")
    return {"passed": not errors, "errors": errors, "warnings": warnings, "words": n}


# Capitalised words that are ordinary in letters and needn't appear in the sources.
_COMMON = {
    "dear",
    "hiring",
    "manager",
    "team",
    "hello",
    "hi",
    "thank",
    "thanks",
    "best",
    "regards",
    "sincerely",
    "kind",
    "warm",
    "linkedin",
    "i'm",
    "i've",
    "i'd",
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "english",
    "india",
    "recruiter",
    "about",
    "looking",
    "currently",
    "recently",
    "during",
    "since",
    "outside",
    "today",
}


async def _context(db: AsyncSession, user_id: uuid.UUID, data: dict) -> tuple[dict, Job | None, Application | None]:
    app = job = None
    if data.get("application_id"):
        app = await db.get(Application, data["application_id"])
        if app is None or app.user_id != user_id:
            raise NotFoundError("Application not found.")
        if app.job_id:
            job = await db.get(Job, app.job_id)
    if data.get("job_id") and job is None:
        job = await db.get(Job, data["job_id"])
        if job is None or (job.is_demo and not get_settings().DEMO_JOBS_ENABLED):
            raise NotFoundError("Job not found.")
    company = (app.company if app else None) or (job.company if job else None)
    role = (
        (app.role if app else None) or (job.title if job else None) or (data.get("target_role") or "").strip() or None
    )
    return {"company": company, "role": role}, job, app


async def generate(db: AsyncSession, user_id: uuid.UUID, data: dict) -> CareerDocument:
    kind = K(data["kind"])
    if kind not in SPEC:
        raise AppError("Tailored resumes are made on the Resume page.", code="use_resume_module")
    spec = SPEC[kind]
    ctx = await candidate_context.load(db, user_id)
    if not ctx.has_resume:
        raise AppError("Upload a resume first: documents are written only from what it says.", code="no_profile")
    target, job, app = await _context(db, user_id, data)
    if spec["needs"] == "target" and not (target["company"] or target["role"]):
        raise AppError("Choose a job or a tracked application for this document.", code="needs_target")
    if spec["needs"] == "application" and app is None:
        raise AppError("Choose a tracked application to follow up on.", code="needs_application")
    project = None
    if spec["needs"] == "project":
        name = (data.get("project") or "").strip().lower()
        project = next((p for p in ctx.projects() if str(p.get("name", "")).strip().lower() == name), None)
        if project is None:
            raise AppError("Choose one of the projects on your resume.", code="needs_project")
    role = target["role"] or ctx.target_role()

    facts = [f"Candidate name: {ctx.name or 'not given'}."]
    if role:
        facts.append(f"Target role: {role}.")
    if target["company"]:
        facts.append(f"Company: {target['company']}.")
    if app is not None:
        facts.append(f"Application status: {app.status.value}.")
        if app.applied_at:
            facts.append(f"Applied on {app.applied_at.date().isoformat()}.")
        if app.interview_at:
            facts.append(f"Interview on {app.interview_at.date().isoformat()}.")
        if app.recruiter_name:
            facts.append(f"Recruiter: {app.recruiter_name}.")
    if project is not None:
        facts.append(f"Project to describe: {project.get('name')}.")
    tone = data.get("tone") or "professional"
    notes = (data.get("notes") or "").strip()[:500]
    job_text = ""
    if job is not None:
        listed = ", ".join(js.skill.display_name for js in job.skills)
        job_text = job.description[:6000] + (f"\nSkills listed for this posting: {listed}." if listed else "")
    user = (
        f"Write {spec['brief']}\nLength: {spec['words'][0]}-{spec['words'][1]} words. Tone: {tone}.\n"
        + "\n".join(facts)
        + (f"\nThe candidate's own notes (their words, may add facts about themselves): {notes}" if notes else "")
        + "\n\n"
        + (untrusted_block("job posting", job_text) + "\n\n" if job_text else "")
        + untrusted_block("resume", ctx.resume_text, 12000)
    )
    sources = "\n".join([ctx.resume_text, job_text, notes, *facts])
    try:
        client = get_llm_client()
    except LLMNotConfiguredError as exc:
        raise ServiceUnavailableError(str(exc), code="llm_not_configured") from exc
    attempts = 0
    try:
        res = await client.complete_json(feature="documents", system=SYSTEM, user=user, schema=Draft, temperature=0.4)
        attempts = 1
        result = check(res.data.content, sources, ctx.resume_text + "\n" + notes, job_text, kind)
        if not result["passed"]:
            fix = (
                user
                + "\n\nYour previous draft broke these rules; rewrite it without them:\n- "
                + "\n- ".join(result["errors"])
            )
            res2 = await client.complete_json(
                feature="documents", system=SYSTEM, user=fix, schema=Draft, temperature=0.3
            )
            attempts = 2
            result2 = check(res2.data.content, sources, ctx.resume_text + "\n" + notes, job_text, kind)
            if result2["passed"] or len(result2["errors"]) < len(result["errors"]):
                res, result = res2, result2
    except LLMError as exc:
        raise ServiceUnavailableError(
            f"The AI provider couldn't write this right now ({type(exc).__name__}). Try again in a minute.",
            code="llm_unavailable",
        ) from exc
    doc = CareerDocument(
        user_id=user_id,
        kind=kind,
        title=res.data.title.strip()[:300],
        content=res.data.content.strip(),
        job_id=job.id if job else None,
        application_id=app.id if app else None,
        resume_version_id=None,
        meta={
            "checks": result,
            "model": res.usage.model,
            "attempts": attempts,
            "tone": tone,
            "target": {k: v for k, v in {**target, "role": role}.items() if v},
            "project": project.get("name") if project else None,
            "generated_at": datetime.now(UTC).isoformat(),
        },
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)
    return doc


async def get(db: AsyncSession, user_id: uuid.UUID, doc_id: uuid.UUID) -> CareerDocument:
    d = await db.get(CareerDocument, doc_id)
    if d is None or d.user_id != user_id:
        raise NotFoundError("Document not found.")
    return d


async def list_for_user(db: AsyncSession, user_id: uuid.UUID, kind: K | None = None) -> list[CareerDocument]:
    stmt = select(CareerDocument).where(CareerDocument.user_id == user_id)
    if kind:
        stmt = stmt.where(CareerDocument.kind == kind)
    return list((await db.execute(stmt.order_by(CareerDocument.updated_at.desc()))).scalars().all())


async def update(db: AsyncSession, user_id: uuid.UUID, doc_id: uuid.UUID, data: dict) -> CareerDocument:
    d = await get(db, user_id, doc_id)
    if data.get("title"):
        d.title = data["title"].strip()[:300]
    if "content" in data and data["content"] is not None:
        if not data["content"].strip():
            raise AppError("The document can't be empty.")
        if data["content"].strip() != d.content:
            d.content = data["content"].strip()
            d.user_edited = True
    await db.commit()
    await db.refresh(d)
    return d


async def delete(db: AsyncSession, user_id: uuid.UUID, doc_id: uuid.UUID) -> None:
    d = await get(db, user_id, doc_id)
    await db.delete(d)
    await db.commit()


def serialize(d: CareerDocument) -> dict:
    meta = d.meta or {}
    checks = meta.get("checks") or {}
    return {
        "id": str(d.id),
        "kind": d.kind.value,
        "kind_label": SPEC[d.kind]["label"] if d.kind in SPEC else d.kind.value,
        "title": d.title,
        "content": d.content,
        "job_id": str(d.job_id) if d.job_id else None,
        "application_id": str(d.application_id) if d.application_id else None,
        "user_edited": d.user_edited,
        # Checks describe the generated draft; once edited, the user owns the text.
        "checks": checks,
        "needs_review": bool(checks) and not checks.get("passed", True) and not d.user_edited,
        "target": meta.get("target") or {},
        "project": meta.get("project"),
        "tone": meta.get("tone"),
        "model": meta.get("model"),
        "created_at": d.created_at.isoformat() if d.created_at else None,
        "updated_at": d.updated_at.isoformat() if d.updated_at else None,
    }


# ---------------------------------------------------------------- export
def _filename(d: CareerDocument, ext: str) -> str:
    base = re.sub(r"[^A-Za-z0-9 _-]+", "", d.title).strip().replace(" ", "_")[:80] or "document"
    return f"{base}.{ext}"


def to_docx(d: CareerDocument) -> tuple[bytes, str]:
    import docx
    from docx.shared import Pt

    doc = docx.Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    for para in re.split(r"\n\s*\n", d.content.strip()):
        doc.add_paragraph(para.strip())
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue(), _filename(d, "docx")


def to_pdf(d: CareerDocument) -> tuple[bytes, str]:
    from fpdf import FPDF

    pdf = FPDF(format="A4")
    pdf.set_margins(22, 22, 22)
    pdf.set_auto_page_break(True, margin=20)
    pdf.add_font("DejaVu", "", str(FONT_DIR / "DejaVuSans.ttf"))
    pdf.add_page()
    pdf.set_font("DejaVu", "", 11)
    w = pdf.w - pdf.l_margin - pdf.r_margin
    for para in re.split(r"\n\s*\n", d.content.strip()):
        pdf.multi_cell(w, 6, para.strip(), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
    return bytes(pdf.output()), _filename(d, "pdf")
