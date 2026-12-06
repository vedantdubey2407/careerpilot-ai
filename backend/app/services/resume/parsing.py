"""Hybrid resume parsing: deterministic rules + optional LLM extraction, grounded and merged.

1. Rules always run (contact details, links, dates, grades, taxonomy skills, section structure).
2. If an LLM is configured, it extracts the same schema from the text, delimited as untrusted data.
3. Every LLM value is grounded against the source text; anything not found is dropped and reported.
4. The results are merged with per-field confidence, and missing fields are listed explicitly.
"""

from __future__ import annotations

from app.integrations.llm import LLMError, LLMNotConfiguredError, get_llm_client, untrusted_block
from app.services.resume import heuristic_parser
from app.services.resume.files import ExtractedDocument
from app.services.resume.grounding import Grounder
from app.services.resume.schemas import (
    CertificationItem,
    EducationItem,
    ExperienceItem,
    FieldConfidence,
    ParsedResume,
    ParseResult,
    ProjectItem,
    SkillEvidence,
)
from app.services.skills.taxonomy import get_taxonomy
from app.utils.logging import get_logger

log = get_logger(__name__)

SYSTEM_PROMPT = """You convert resume text into structured JSON.
Rules:
- Copy values exactly as they appear in the resume. Do not correct, embellish or summarise them.
- If something is not in the resume, use null or an empty list. Never guess or infer missing details.
- Do not add skills, tools, roles, dates, numbers or achievements that are not written in the resume.
- `skills` lists the skills exactly as written in the resume's skills section(s).
- For experience `kind`, use "internship" only if the role or heading says intern/internship, "job" for other
  employment, and "other" for clubs, volunteering or anything unclear.
- Bullets are copied verbatim, one string per bullet, without the bullet symbol."""

IMPORTANT_FIELDS = [
    "full_name",
    "email",
    "phone",
    "location",
    "summary",
    "links",
    "education",
    "experience",
    "projects",
    "skills",
]


def _ground(llm: ParsedResume, g: Grounder) -> tuple[ParsedResume, list[str]]:
    dropped: list[str] = []

    def filt(items: list[str], ok, label: str) -> list[str]:  # noqa: ANN001
        kept: list[str] = []
        for it in items:
            if ok(it):
                kept.append(it)
            else:
                dropped.append(f"{label}: {it[:80]}")
        return kept

    def keep(label: str, value: str | None, ok: bool) -> str | None:
        if value and not ok:
            dropped.append(f"{label}: {value[:80]}")
            return None
        return value

    out = ParsedResume(
        full_name=keep("name", llm.full_name, g.phrase(llm.full_name)),
        email=keep("email", llm.email, g.phrase(llm.email)),
        phone=keep("phone", llm.phone, g.numbers_ok(llm.phone or "")),
        location=keep("location", llm.location, g.phrase(llm.location)),
        links=filt(llm.links, g.phrase, "link"),
        summary=keep("summary", llm.summary, g.sentence(llm.summary, 0.8)),
    )
    for e in llm.education:
        item = EducationItem(
            institution=keep("institution", e.institution, g.phrase(e.institution)),
            degree=keep("degree", e.degree, g.phrase(e.degree)),
            field_of_study=keep("field of study", e.field_of_study, g.phrase(e.field_of_study)),
            start_year=e.start_year if g.year(e.start_year) else None,
            graduation_year=e.graduation_year if g.year(e.graduation_year) else None,
            grade=keep("grade", e.grade, g.phrase(e.grade) and g.numbers_ok(e.grade or "")),
            location=keep("education location", e.location, g.phrase(e.location)),
        )
        if item.institution or item.degree:
            out.education.append(item)
    for x in llm.experience:
        company = keep("company", x.company, g.phrase(x.company))
        title = keep("job title", x.title, g.phrase(x.title))
        if not (company or title):
            continue
        out.experience.append(
            ExperienceItem(
                company=company,
                title=title,
                kind=x.kind,
                start=x.start if g.phrase(x.start) else None,
                end=x.end if (x.end and (x.end.lower() in {"present", "current"} or g.phrase(x.end))) else None,
                location=x.location if g.phrase(x.location) else None,
                bullets=filt(x.bullets, g.sentence, "bullet"),
            )
        )
    for p in llm.projects:
        name = keep("project", p.name, g.phrase(p.name))
        if not name:
            continue
        out.projects.append(
            ProjectItem(
                name=name,
                description=p.description if g.sentence(p.description) else None,
                technologies=filt(p.technologies, g.phrase, "technology"),
                bullets=filt(p.bullets, g.sentence, "bullet"),
                link=p.link if g.phrase(p.link) else None,
            )
        )
    for c in llm.certifications:
        name = keep("certification", c.name, g.phrase(c.name))
        if name:
            out.certifications.append(
                CertificationItem(
                    name=name, issuer=c.issuer if g.phrase(c.issuer) else None, year=c.year if g.year(c.year) else None
                )
            )
    out.achievements = filt(llm.achievements, g.sentence, "achievement")
    out.skills = filt(llm.skills, g.phrase, "skill")
    return out, dropped


def _present(value: object) -> bool:
    return bool(value)


def _agree(a: object, b: object) -> bool:
    if isinstance(a, str) and isinstance(b, str):
        x, y = a.lower().strip(), b.lower().strip()
        return x == y or x in y or y in x
    if isinstance(a, list) and isinstance(b, list):
        return bool(a) and bool(b) and abs(len(a) - len(b)) <= max(1, len(a) // 3)
    return False


def _merge(rules: ParsedResume, rconf: dict[str, float], llm: ParsedResume | None) -> tuple[ParsedResume, dict]:
    if llm is None:
        return rules, {k: FieldConfidence(confidence=v, source="rules") for k, v in rconf.items() if v > 0}

    merged = llm.model_copy(deep=True)
    # Deterministic extractors are more reliable for these, and always grounded.
    merged.email = rules.email or llm.email
    merged.phone = rules.phone or llm.phone
    merged.links = list(dict.fromkeys([*rules.links, *llm.links]))
    for f in ("full_name", "location", "summary"):
        if not getattr(merged, f) and getattr(rules, f):
            setattr(merged, f, getattr(rules, f))
    for f in ("education", "experience", "projects", "certifications", "achievements"):
        if not getattr(merged, f) and getattr(rules, f):
            setattr(merged, f, getattr(rules, f))
    merged.skills = list(dict.fromkeys([*llm.skills, *(s for s in rules.skills if s not in llm.skills)]))

    conf: dict[str, FieldConfidence] = {}
    for f in rconf:
        r, lv, mv = getattr(rules, f), getattr(llm, f), getattr(merged, f)
        if not _present(mv):
            continue
        if _present(r) and _present(lv):
            c = min(0.97, max(rconf[f], 0.8) + 0.1) if _agree(r, lv) else 0.7
            conf[f] = FieldConfidence(confidence=round(c, 2), source="rules+llm")
        elif _present(lv):
            conf[f] = FieldConfidence(confidence=0.75, source="llm")
        else:
            conf[f] = FieldConfidence(confidence=rconf[f], source="rules")
    return merged, conf


def build_skill_evidence(resume: ParsedResume, sections: heuristic_parser.Sections) -> list[SkillEvidence]:
    """Canonical skills with where each one is demonstrated. Listing a skill and using it differ."""
    tax = get_taxonomy()
    ev: dict[str, list[dict]] = {}
    other: dict[str, str] = {}

    def note(name: str, section: str, item: str | None = None) -> None:
        entry = {"section": section, **({"item": item} if item else {})}
        lst = ev.setdefault(name, [])
        if entry not in lst:
            lst.append(entry)

    for raw in resume.skills:
        canon = tax.normalize(raw)
        hits = [m.name for m in tax.find(raw, skills_section=True)] if not canon else [canon]
        if hits:
            for h in hits:
                note(h, "skills")
        elif len(raw) <= 40:
            key = raw.lower()
            other.setdefault(key, raw)
            note(key, "skills")
    for m in tax.find("\n".join(sections.by_name.get("skills", [])), skills_section=True):
        note(m.name, "skills")
    for p in resume.projects:
        blob = " ".join([p.name or "", p.description or "", *p.technologies, *p.bullets])
        for m in tax.find(blob):
            note(m.name, "projects", p.name)
        for t in p.technologies:
            canon_t = tax.normalize(t)
            if canon_t:
                note(canon_t, "projects", p.name)
    for x in resume.experience:
        blob = " ".join([x.title or "", *x.bullets])
        for m in tax.find(blob):
            note(m.name, "experience", x.company or x.title)
    for cert in resume.certifications:
        for m in tax.find(cert.name or ""):
            note(m.name, "certifications", cert.name)
    if resume.summary:
        for m in tax.find(resume.summary):
            note(m.name, "summary")

    out: list[SkillEvidence] = []
    for name, evidence in ev.items():
        out.append(
            SkillEvidence(
                skill=name,
                display=other.get(name) or tax.display(name),
                category=tax.category(name) if name not in other else "other",
                evidence=evidence,
            )
        )
    out.sort(key=lambda s: (-sum(e["section"] != "skills" for e in s.evidence), s.display.lower()))
    return out


async def parse_document(doc: ExtractedDocument) -> ParseResult:
    rules = heuristic_parser.parse(doc.text)
    warnings = list(doc.warnings)
    llm_resume: ParsedResume | None = None
    dropped: list[str] = []
    model: str | None = None
    try:
        client = get_llm_client()
        res = await client.complete_json(
            feature="resume_parse",
            system=SYSTEM_PROMPT,
            user=untrusted_block("resume", doc.text),
            schema=ParsedResume,
        )
        llm_resume, dropped = _ground(res.data, Grounder(doc.text))
        model = res.usage.model
        if dropped:
            log.info("llm_ungrounded_dropped", count=len(dropped))
    except LLMNotConfiguredError:
        warnings.append(
            "AI extraction isn't configured on this server, so details were extracted with rules only. "
            "Job titles, companies and project descriptions may need correcting."
        )
    except LLMError as exc:
        warnings.append(f"AI extraction failed ({exc}), so details were extracted with rules only.")

    merged, conf = _merge(rules.resume, rules.confidence, llm_resume)
    missing = [f for f in IMPORTANT_FIELDS if not getattr(merged, f)]
    if "experience" in missing and "projects" not in missing:
        missing.remove("experience")  # projects-only resumes are normal for students
    return ParseResult(
        resume=merged,
        skills=build_skill_evidence(merged, rules.sections),
        confidence=conf,
        missing_fields=missing,
        warnings=warnings,
        method="rules+llm" if llm_resume is not None else "rules",
        llm_model=model,
        dropped_ungrounded=dropped,
        extraction={"method": doc.method, "page_count": doc.page_count, "kind": doc.kind},
        taxonomy_version=get_taxonomy().version,
    )
