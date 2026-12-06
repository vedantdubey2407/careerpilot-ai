"""Resume workflow orchestration: upload → store → extract → parse → analyse → version → profile sync."""

from __future__ import annotations

import hashlib
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.errors import AppError, ConflictError, NotFoundError, ServiceUnavailableError
from app.integrations.llm import LLMNotConfiguredError, LLMUnavailableError
from app.integrations.storage import StorageError, get_storage
from app.models import CandidateProfile, CandidateSkill, Resume, ResumeVersion, UserProfile
from app.models.enums import ResumeStatus, SkillLevel
from app.repositories.resume_repository import CandidateRepository, ResumeRepository
from app.services.matching.experience import summarize_experience
from app.services.resume import export as exporter
from app.services.resume.analysis import AnalysisReport, analyze
from app.services.resume.files import ResumeFileError, extract_text, mime_for, validate_upload
from app.services.resume.improvement import ImprovementOut, improve_text
from app.services.resume.parsing import parse_document
from app.services.resume.schemas import ParseResult
from app.services.skills.taxonomy import get_taxonomy
from app.utils.logging import get_logger

log = get_logger(__name__)

_FILE_ERROR_STATUS = {"file_too_large": 413, "unsupported_type": 415, "macro_document": 415}


def file_error(exc: ResumeFileError) -> AppError:
    return AppError(exc.message, code=exc.code, status_code=_FILE_ERROR_STATUS.get(exc.code, 422))


def render_text(pr: ParseResult) -> str:
    """Plain-text rendering of a parsed version (used to analyse generated versions)."""
    r = pr.resume
    lines = [r.full_name or "", exporter._contact_line(r)]
    for heading, items in exporter._sections(r):
        lines.append(heading)
        for title, sub, bullets in items:
            lines += [x for x in (title, sub) if x]
            lines += [f"• {b}" for b in bullets]
    return "\n".join(lines)


class ResumeService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.repo = ResumeRepository(db)
        self.cand = CandidateRepository(db)

    # ------------------------------------------------------------------ upload
    async def upload(self, user_id: uuid.UUID, filename: str, data: bytes, make_primary: bool | None) -> Resume:
        try:
            kind = validate_upload(data)
        except ResumeFileError as exc:
            raise file_error(exc) from exc
        sha = hashlib.sha256(data).hexdigest()
        if (existing := await self.repo.get_by_sha(user_id, sha)) is not None:
            raise ConflictError(
                "You've already uploaded this exact file.",
                code="duplicate_resume",
                details={"resume_id": str(existing.id)},
            )
        rid = uuid.uuid4()
        key = f"resumes/{user_id}/{rid}.{kind}"
        try:
            await get_storage().put(key, data, mime_for(kind))
        except StorageError as exc:
            raise ServiceUnavailableError("File storage is unavailable. Try again shortly.") from exc
        first = await self.repo.count_for_user(user_id) == 0
        primary = first if make_primary is None else (make_primary or first)
        if primary:
            for r in await self.repo.list_for_user(user_id):
                r.is_primary = False
        safe_name = "".join(c for c in filename if c.isprintable() and c not in '/\\<>:"|?*')[-200:] or f"resume.{kind}"
        resume = Resume(
            id=rid,
            user_id=user_id,
            original_filename=safe_name,
            storage_key=key,
            content_type=mime_for(kind),
            size_bytes=len(data),
            sha256=sha,
            status=ResumeStatus.uploaded,
            is_primary=primary,
        )
        self.db.add(resume)
        await self.db.commit()
        return resume

    # ----------------------------------------------------------------- process
    async def process(self, resume_id: uuid.UUID) -> None:
        """Extract, parse, analyse and create version 1. Safe to re-run (creates a new version)."""
        resume = await self.repo.get_by_id(resume_id)
        if resume is None:
            return
        from app.integrations.llm import usage as usage_log

        usage_log.set_user(resume.user_id)  # background job: attribute AI usage to the resume's owner
        resume.status = ResumeStatus.processing
        resume.error = None
        await self.db.commit()
        try:
            data = await get_storage().get(resume.storage_key)
            doc = extract_text(data, "pdf" if resume.storage_key.endswith(".pdf") else "docx")
            parsed = await parse_document(doc)
            role = await self._default_role(resume.user_id)
            report = analyze(parsed, doc.text, role)
            number = max((v.version_number for v in resume.versions), default=0) + 1
            version = ResumeVersion(
                resume_id=resume.id,
                version_number=number,
                label="Original upload" if number == 1 else f"Re-processed upload ({number})",
                target_role=role,
                extracted_text=doc.text,
                parsed_data=parsed.model_dump(mode="json"),
                analysis=report.model_dump(mode="json"),
                is_optimized=False,
            )
            self.db.add(version)
            resume.status = ResumeStatus.parsed
            await self.db.flush()
            if resume.is_primary:
                await self.sync_candidate(resume.user_id, version, parsed)
            await self.db.commit()
            log.info(
                "resume_processed",
                resume_id=str(resume.id),
                method=parsed.method,
                skills=len(parsed.skills),
                score=report.overall_score,
            )
        except ResumeFileError as exc:
            await self.db.rollback()
            await self._fail(resume_id, exc.message)
        except Exception as exc:  # noqa: BLE001 — never leave a resume stuck in "processing"
            await self.db.rollback()
            log.exception("resume_processing_failed", resume_id=str(resume_id), error_type=type(exc).__name__)
            await self._fail(resume_id, "Something went wrong while reading this resume. Try uploading it again.")

    async def _fail(self, resume_id: uuid.UUID, message: str) -> None:
        r = await self.repo.get_by_id(resume_id)
        if r is not None:
            r.status = ResumeStatus.failed
            r.error = message
            await self.db.commit()

    async def _default_role(self, user_id: uuid.UUID) -> str | None:
        res = await self.db.execute(select(UserProfile.target_roles).where(UserProfile.user_id == user_id))
        roles = res.scalar_one_or_none() or []
        return roles[0] if roles else None

    # ------------------------------------------------------- candidate profile
    async def sync_candidate(self, user_id: uuid.UUID, version: ResumeVersion, parsed: ParseResult) -> None:
        r = parsed.resume
        profile = await self.cand.get_profile(user_id)
        if profile is None:
            profile = CandidateProfile(user_id=user_id)
            self.db.add(profile)
        if not profile.user_corrected:
            profile.full_name, profile.email, profile.phone = r.full_name, r.email, r.phone
            profile.location, profile.summary = r.location, r.summary
            profile.education = [e.model_dump(mode="json") for e in r.education]
            profile.experience = [e.model_dump(mode="json") for e in r.experience]
            profile.projects = [p.model_dump(mode="json") for p in r.projects]
            profile.certifications = [c.model_dump(mode="json") for c in r.certifications]
            profile.achievements = list(r.achievements)
            profile.extraction_confidence = {k: v.model_dump() for k, v in parsed.confidence.items()}
            profile.missing_fields = list(parsed.missing_fields)
        profile.resume_version_id = version.id
        exp = summarize_experience(profile.experience or [])
        profile.total_experience_months = exp.total_months if exp.dated_roles else None

        # Resume-derived skills are replaced; skills the user added by hand are kept.
        await self.cand.delete_skills(user_id, source="resume")
        user_skills = {cs.skill_id for cs in await self.cand.list_skills(user_id)}
        ids = await self.cand.ensure_skills([(s.skill, s.display, s.category) for s in parsed.skills])
        for s in parsed.skills:
            sid = ids.get(s.skill)
            if sid is None or sid in user_skills:
                continue
            demonstrated = any(e["section"] in ("projects", "experience") for e in s.evidence)
            self.db.add(
                CandidateSkill(
                    user_id=user_id,
                    skill_id=sid,
                    level=SkillLevel.not_assessed,
                    evidence=s.evidence,
                    source="resume",
                    confidence=0.8 if demonstrated else 0.6,
                )
            )

    async def set_primary(self, user_id: uuid.UUID, resume_id: uuid.UUID) -> Resume:
        resume = await self.owned(user_id, resume_id)
        for r in await self.repo.list_for_user(user_id):
            r.is_primary = r.id == resume.id
        latest = self.latest_version(resume)
        if latest is not None and latest.parsed_data:
            await self.sync_candidate(user_id, latest, ParseResult.model_validate(latest.parsed_data))
        await self.db.commit()
        return resume

    # ------------------------------------------------------------------ access
    async def owned(self, user_id: uuid.UUID, resume_id: uuid.UUID) -> Resume:
        r = await self.repo.get_owned(user_id, resume_id)
        if r is None:
            raise NotFoundError("Resume not found")
        return r

    @staticmethod
    def latest_version(resume: Resume, *, original_only: bool = False) -> ResumeVersion | None:
        vs = [v for v in resume.versions if not (original_only and v.is_optimized)]
        return max(vs, key=lambda v: v.version_number) if vs else None

    def version_or_404(self, resume: Resume, version_id: uuid.UUID | None) -> ResumeVersion:
        v = (
            next((x for x in resume.versions if x.id == version_id), None)
            if version_id
            else self.latest_version(resume)
        )
        if v is None:
            raise NotFoundError("No parsed version is available for this resume yet.", code="not_parsed")
        return v

    async def delete(self, user_id: uuid.UUID, resume_id: uuid.UUID) -> None:
        resume = await self.owned(user_id, resume_id)
        was_primary = resume.is_primary
        try:
            await get_storage().delete(resume.storage_key)
        except StorageError:
            log.warning("resume_file_delete_failed", resume_id=str(resume_id))
        await self.db.delete(resume)
        await self.db.flush()
        if was_primary:
            await self.cand.delete_skills(user_id, source="resume")
            remaining = await self.repo.list_for_user(user_id)
            if remaining:
                await self.set_primary(user_id, remaining[0].id)
                return
        await self.db.commit()

    # ---------------------------------------------------------------- analysis
    async def analyze(
        self, user_id: uuid.UUID, resume_id: uuid.UUID, version_id: uuid.UUID | None, target_role: str | None
    ) -> tuple[ResumeVersion, AnalysisReport]:
        resume = await self.owned(user_id, resume_id)
        v = self.version_or_404(resume, version_id)
        parsed = ParseResult.model_validate(v.parsed_data)
        text = v.extracted_text or render_text(parsed)
        report = analyze(parsed, text, target_role if target_role is not None else v.target_role)
        v.analysis = report.model_dump(mode="json")
        if target_role is not None:
            v.target_role = target_role or None
        await self.db.commit()
        return v, report

    # ------------------------------------------------------------- AI rewrites
    async def improve(
        self, user_id: uuid.UUID, resume_id: uuid.UUID, kind, text: str, target_role: str | None
    ) -> ImprovementOut:
        resume = await self.owned(user_id, resume_id)
        v = self.version_or_404(resume, None)
        source_text = v.extracted_text or render_text(ParseResult.model_validate(v.parsed_data))
        if kind != "summary" and text.strip() and text.strip().lower() not in source_text.lower():
            # Rewrites are for the user's own resume content, not arbitrary text.
            ok = any(
                text.strip().lower() in b.lower() or b.lower() in text.strip().lower()
                for b in _all_bullets(ParseResult.model_validate(v.parsed_data))
            )
            if not ok:
                raise AppError(
                    "That text isn't in this resume. Pick a bullet from the resume to improve.",
                    code="text_not_in_resume",
                )
        try:
            return await improve_text(kind, text, source_text, target_role)
        except LLMNotConfiguredError as exc:
            raise ServiceUnavailableError(str(exc), code="llm_not_configured") from exc
        except LLMUnavailableError as exc:
            raise ServiceUnavailableError(str(exc), code="llm_unavailable") from exc

    async def optimize(self, user_id: uuid.UUID, resume_id: uuid.UUID, target_role: str) -> ResumeVersion:
        """Create a role-specific version: guarded summary + weak-bullet rewrites + role-ordered skills."""
        s = get_settings()
        resume = await self.owned(user_id, resume_id)
        base = self.latest_version(resume, original_only=True)
        if base is None:
            raise NotFoundError("This resume hasn't been parsed yet.", code="not_parsed")
        parsed = ParseResult.model_validate(base.parsed_data)
        text = base.extracted_text or render_text(parsed)
        report = analyze(parsed, text, target_role)
        weak = {w.text for w in report.weak_bullets}
        changes: list[dict] = []
        new = parsed.model_copy(deep=True)
        try:
            summ = await improve_text("summary", parsed.resume.summary or "", text, target_role)
            changes.append(_change("Summary", summ))
            if summ.improved:
                new.resume.summary = summ.improved
            budget = s.MAX_OPTIMIZE_REWRITES
            for group, items in (("Experience", new.resume.experience), ("Project", new.resume.projects)):
                for item in items:
                    label = f"{group}: {getattr(item, 'company', None) or getattr(item, 'name', None) or ''}"
                    for i, b in enumerate(item.bullets):
                        if b not in weak or budget <= 0:
                            continue
                        budget -= 1
                        out = await improve_text("bullet", b, text, target_role)
                        changes.append(_change(label, out))
                        if out.improved:
                            item.bullets[i] = out.improved
        except LLMNotConfiguredError as exc:
            raise ServiceUnavailableError(str(exc), code="llm_not_configured") from exc
        except LLMUnavailableError as exc:
            raise ServiceUnavailableError(str(exc), code="llm_unavailable") from exc

        role = get_taxonomy().role(target_role)
        if role:
            wanted = [*role.core, *role.common]
            tax = get_taxonomy()
            new.resume.skills.sort(key=lambda raw: wanted.index(n) if (n := tax.normalize(raw)) in wanted else 999)
        new.warnings = [*new.warnings, f"Generated for {target_role}. Review every change before using it."]
        new_text = render_text(new)
        new_report = analyze(new, new_text, target_role)
        number = max(v.version_number for v in resume.versions) + 1
        version = ResumeVersion(
            resume_id=resume.id,
            version_number=number,
            label=f"Tailored for {target_role}"[:200],
            target_role=target_role,
            extracted_text=None,
            parsed_data={
                **new.model_dump(mode="json"),
                "optimization": {"base_version_id": str(base.id), "changes": changes},
            },
            analysis=new_report.model_dump(mode="json"),
            is_optimized=True,
        )
        self.db.add(version)
        await self.db.commit()
        await self.db.refresh(version)
        return version

    async def export(
        self, user_id: uuid.UUID, resume_id: uuid.UUID, version_id: uuid.UUID, fmt: str
    ) -> tuple[bytes, str, str]:
        resume = await self.owned(user_id, resume_id)
        v = self.version_or_404(resume, version_id)
        parsed = ParseResult.model_validate(v.parsed_data).resume
        base = (parsed.full_name or "resume").replace(" ", "_")
        suffix = f"v{v.version_number}"
        if fmt == "docx":
            return exporter.to_docx(parsed), mime_for("docx"), f"{base}_{suffix}.docx"
        return exporter.to_pdf(parsed), mime_for("pdf"), f"{base}_{suffix}.pdf"


def _all_bullets(pr: ParseResult) -> list[str]:
    return [b for x in pr.resume.experience for b in x.bullets] + [b for p in pr.resume.projects for b in p.bullets]


def _change(location: str, out: ImprovementOut) -> dict:
    return {
        "location": location,
        "original": out.original,
        "improved": out.improved,
        "blocked": out.improved is None,
        "issues": out.guard.issues,
        "suggestion_for_user": out.suggestion_for_user,
    }
