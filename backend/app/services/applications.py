"""Application tracker.

One record per job per user (a unique constraint), and manual entries for jobs found elsewhere are
deduplicated by company + role. Every status change is appended to `status_history` with a timestamp.

The tracker and match feedback stay in step: saving / marking interested / applied on a match creates or
advances the tracker entry, and a tracker entry for a collected posting records the same feedback so
matches learn from it. Status only moves forward automatically; the user can set any status by hand.
Nothing here contacts employers or submits applications.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.errors import AppError, ConflictError, NotFoundError
from app.models import Application, Job, RecommendationFeedback
from app.models.enums import ApplicationStatus, FeedbackType

S = ApplicationStatus
# Order of the normal path; used only to decide whether an automatic update moves an entry forward.
PIPELINE = [S.saved, S.interested, S.applied, S.assessment, S.interview, S.offer]
CLOSED = {S.offer, S.rejected, S.withdrawn}
FEEDBACK_STATUS = {
    FeedbackType.saved: S.saved,
    FeedbackType.interested: S.interested,
    FeedbackType.applied: S.applied,
}
STATUS_FEEDBACK = {v: k for k, v in FEEDBACK_STATUS.items()}
EDITABLE = (
    "company",
    "role",
    "job_url",
    "applied_at",
    "interview_at",
    "followup_at",
    "recruiter_name",
    "recruiter_email",
    "notes",
    "outcome",
)


def _now() -> datetime:
    return datetime.now(UTC)


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _rank(s: ApplicationStatus) -> int:
    return PIPELINE.index(s) if s in PIPELINE else len(PIPELINE)


def _log(app: Application, status: ApplicationStatus, note: str | None, by: str) -> None:
    entry = {"status": status.value, "at": _now().isoformat(), "by": by}
    if note:
        entry["note"] = note[:500]
    app.status_history = [*(app.status_history or []), entry]


def _set_status(app: Application, status: ApplicationStatus, note: str | None, by: str) -> None:
    if app.status == status and app.status_history:
        return
    app.status = status
    if status == S.applied and app.applied_at is None:
        app.applied_at = _now()
    _log(app, status, note, by)


async def _visible_job(db: AsyncSession, job_id: uuid.UUID) -> Job:
    job = await db.get(Job, job_id)
    if job is None or (job.is_demo and not get_settings().DEMO_JOBS_ENABLED):
        raise NotFoundError("Job not found.")
    return job


async def get(db: AsyncSession, user_id: uuid.UUID, app_id: uuid.UUID) -> Application:
    app = await db.get(Application, app_id)
    if app is None or app.user_id != user_id:
        raise NotFoundError("Application not found.")
    return app


async def for_job(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID) -> Application | None:
    res = await db.execute(select(Application).where(Application.user_id == user_id, Application.job_id == job_id))
    return res.scalar_one_or_none()


async def _manual_duplicate(db: AsyncSession, user_id: uuid.UUID, company: str, role: str) -> Application | None:
    rows = await db.execute(select(Application).where(Application.user_id == user_id, Application.job_id.is_(None)))
    for a in rows.scalars():
        if _key(a.company) == _key(company) and _key(a.role) == _key(role):
            return a
    return None


async def _record_feedback(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID, status: ApplicationStatus) -> None:
    """Mirror a tracker status into match feedback (latest feedback per job is what matching reads)."""
    fb = STATUS_FEEDBACK.get(status)
    if fb is None:
        return
    db.add(RecommendationFeedback(user_id=user_id, job_id=job_id, feedback=fb))


async def create(db: AsyncSession, user_id: uuid.UUID, data: dict) -> Application:
    status = S(data.get("status") or S.saved)
    job_id = data.get("job_id")
    if job_id:
        job = await _visible_job(db, job_id)
        if existing := await for_job(db, user_id, job_id):
            raise ConflictError(
                "This job is already in your tracker.", code="duplicate_application", details={"id": str(existing.id)}
            )
        app = Application(
            user_id=user_id,
            job_id=job.id,
            company=(data.get("company") or job.company)[:200],
            role=(data.get("role") or job.title)[:300],
            job_url=data.get("job_url") or job.url,
        )
    else:
        company, role = (data.get("company") or "").strip(), (data.get("role") or "").strip()
        if not company or not role:
            raise AppError("Add the company and the role.", code="missing_fields")
        if existing := await _manual_duplicate(db, user_id, company, role):
            raise ConflictError(
                f"You already track {existing.role} at {existing.company}.",
                code="duplicate_application",
                details={"id": str(existing.id)},
            )
        app = Application(user_id=user_id, company=company[:200], role=role[:300], job_url=data.get("job_url"))
    for k in EDITABLE:
        if k in data and k not in ("company", "role") and data[k] is not None:
            setattr(app, k, data[k])
    app.status_history = []
    _set_status(app, status, data.get("note"), "you")
    db.add(app)
    if app.job_id:
        await _record_feedback(db, user_id, app.job_id, status)
    await db.commit()
    await db.refresh(app)
    return app


async def update(db: AsyncSession, user_id: uuid.UUID, app_id: uuid.UUID, data: dict) -> Application:
    app = await get(db, user_id, app_id)
    for k in EDITABLE:
        if k in data:
            v = data[k]
            if k in ("company", "role") and not (v or "").strip():
                raise AppError(f"The {k} can't be empty.")
            setattr(app, k, v.strip() if isinstance(v, str) else v)
    if data.get("status"):
        new = S(data["status"])
        if new != app.status:
            _set_status(app, new, data.get("note"), "you")
            if app.job_id:
                await _record_feedback(db, user_id, app.job_id, new)
    elif data.get("note"):
        _log(app, app.status, data["note"], "you")
    if app.company and app.role and not app.job_id:
        dup = await _manual_duplicate(db, user_id, app.company, app.role)
        if dup is not None and dup.id != app.id:
            raise ConflictError("Another entry already tracks this company and role.", code="duplicate_application")
    await db.commit()
    await db.refresh(app)
    return app


async def delete(db: AsyncSession, user_id: uuid.UUID, app_id: uuid.UUID) -> None:
    app = await get(db, user_id, app_id)
    if app.job_id:
        # Removing it from the tracker also removes the saved/applied mark on the match.
        from app.services.matching.service import RecommendationService

        await RecommendationService(db).clear_feedback(user_id, app.job_id)
    await db.delete(app)
    await db.commit()


async def list_for_user(
    db: AsyncSession, user_id: uuid.UUID, status: ApplicationStatus | None = None, q: str | None = None
) -> list[Application]:
    stmt = select(Application).where(Application.user_id == user_id)
    if status:
        stmt = stmt.where(Application.status == status)
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(func.lower(Application.company).like(like) | func.lower(Application.role).like(like))
    rows = await db.execute(stmt.order_by(Application.updated_at.desc()))
    return list(rows.scalars().all())


async def reminders(db: AsyncSession, user_id: uuid.UUID, days: int = 7) -> list[Application]:
    """Open entries with a follow-up date up to `days` ahead, overdue ones included."""
    until = _now() + timedelta(days=days)
    rows = await db.execute(
        select(Application)
        .where(
            and_(
                Application.user_id == user_id,
                Application.followup_at.is_not(None),
                Application.followup_at <= until,
                Application.status.not_in(list(CLOSED)),
            )
        )
        .order_by(Application.followup_at)
    )
    return list(rows.scalars().all())


async def sync_from_feedback(db: AsyncSession, user_id: uuid.UUID, job_id: uuid.UUID, feedback: FeedbackType) -> None:
    """Called after match feedback. Creates the tracker entry or moves it forward; never backwards.
    Doesn't commit: the caller does."""
    status = FEEDBACK_STATUS.get(feedback)
    if status is None:
        return
    app = await for_job(db, user_id, job_id)
    if app is None:
        job = await _visible_job(db, job_id)
        app = Application(
            user_id=user_id, job_id=job.id, company=job.company[:200], role=job.title[:300], job_url=job.url
        )
        app.status_history = []
        _set_status(app, status, None, "matches")
        db.add(app)
    elif app.status not in CLOSED and _rank(status) > _rank(app.status):
        _set_status(app, status, None, "matches")


def serialize(app: Application, job: Job | None = None) -> dict:
    now = _now()
    return {
        "id": str(app.id),
        "job_id": str(app.job_id) if app.job_id else None,
        "company": app.company,
        "role": app.role,
        "job_url": app.job_url,
        "status": app.status.value,
        "applied_at": app.applied_at.isoformat() if app.applied_at else None,
        "interview_at": app.interview_at.isoformat() if app.interview_at else None,
        "followup_at": app.followup_at.isoformat() if app.followup_at else None,
        "followup_due": bool(app.followup_at and app.followup_at <= now and app.status not in CLOSED),
        "recruiter_name": app.recruiter_name,
        "recruiter_email": app.recruiter_email,
        "notes": app.notes,
        "outcome": app.outcome,
        "status_history": app.status_history or [],
        "created_at": app.created_at.isoformat() if app.created_at else None,
        "updated_at": app.updated_at.isoformat() if app.updated_at else None,
        "job": (
            {
                "id": str(job.id),
                "location": job.location,
                "is_active": job.is_active,
                "is_demo": job.is_demo,
                "source": job.source,
            }
            if job
            else None
        ),
    }
