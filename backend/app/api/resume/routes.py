from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status

from app.api.deps import DB, CurrentUser
from app.config import get_settings
from app.core.errors import AppError
from app.core.tasks import dispatch_resume_processing
from app.middleware.rate_limit import rate_limiter
from app.models import Resume, ResumeVersion
from app.schemas.common import Message
from app.schemas.resume import (
    AnalyzeRequest,
    ImproveRequest,
    OptimizeRequest,
    ResumeOut,
    UploadResponse,
    VersionDetail,
    VersionSummary,
)
from app.services.resume.improvement import ImprovementOut
from app.services.resume.service import ResumeService

router = APIRouter(prefix="/resume", tags=["resume"])
_ai_limit = [Depends(rate_limiter("ai", "AI_RATE_LIMIT_PER_MINUTE"))]


def _summary(v: ResumeVersion) -> VersionSummary:
    out = VersionSummary.model_validate(v)
    out.overall_score = (v.analysis or {}).get("overall_score")
    return out


def _resume_out(r: Resume) -> ResumeOut:
    out = ResumeOut.model_validate(r, from_attributes=True)
    out.versions = [_summary(v) for v in sorted(r.versions, key=lambda v: v.version_number)]
    return out


def _detail(v: ResumeVersion) -> VersionDetail:
    base = _summary(v)
    return VersionDetail(**base.model_dump(), parsed=v.parsed_data or {}, analysis=v.analysis)


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload(
    db: DB,
    user: CurrentUser,
    file: Annotated[UploadFile, File(description="PDF or DOCX, up to MAX_UPLOAD_MB")],
    make_primary: Annotated[bool | None, Form()] = None,
) -> UploadResponse:
    limit = get_settings().MAX_UPLOAD_MB * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise AppError(
            f"Files must be {get_settings().MAX_UPLOAD_MB} MB or smaller.", code="file_too_large", status_code=413
        )
    svc = ResumeService(db)
    uid = user.id
    resume = await svc.upload(uid, file.filename or "resume", data, make_primary)
    rid = resume.id
    mode = await dispatch_resume_processing(rid)
    db.expire_all()
    fresh = await svc.owned(uid, rid)
    return UploadResponse(resume=_resume_out(fresh), processing=mode)  # type: ignore[arg-type]


@router.get("", response_model=list[ResumeOut])
async def list_resumes(db: DB, user: CurrentUser) -> list[ResumeOut]:
    return [_resume_out(r) for r in await ResumeService(db).repo.list_for_user(user.id)]


@router.get("/{resume_id}", response_model=ResumeOut)
async def get_resume(resume_id: uuid.UUID, db: DB, user: CurrentUser) -> ResumeOut:
    return _resume_out(await ResumeService(db).owned(user.id, resume_id))


@router.get("/{resume_id}/versions/{version_id}", response_model=VersionDetail)
async def get_version(resume_id: uuid.UUID, version_id: uuid.UUID, db: DB, user: CurrentUser) -> VersionDetail:
    svc = ResumeService(db)
    return _detail(svc.version_or_404(await svc.owned(user.id, resume_id), version_id))


@router.get("/{resume_id}/report")
async def get_report(resume_id: uuid.UUID, db: DB, user: CurrentUser, version_id: uuid.UUID | None = None) -> dict:
    svc = ResumeService(db)
    v = svc.version_or_404(await svc.owned(user.id, resume_id), version_id)
    if not v.analysis:
        raise AppError("This version hasn't been analysed yet.", code="not_analysed", status_code=404)
    return {"version_id": str(v.id), "report": v.analysis}


@router.post("/analyze")
async def analyze(body: AnalyzeRequest, db: DB, user: CurrentUser) -> dict:
    v, report = await ResumeService(db).analyze(user.id, body.resume_id, body.version_id, body.target_role)
    return {"version_id": str(v.id), "report": report.model_dump(mode="json")}


@router.post("/improve", response_model=ImprovementOut, dependencies=_ai_limit)
async def improve(body: ImproveRequest, db: DB, user: CurrentUser) -> ImprovementOut:
    return await ResumeService(db).improve(user.id, body.resume_id, body.kind, body.text, body.target_role)


@router.post("/optimize", response_model=VersionDetail, status_code=201, dependencies=_ai_limit)
async def optimize(body: OptimizeRequest, db: DB, user: CurrentUser) -> VersionDetail:
    v = await ResumeService(db).optimize(user.id, body.resume_id, body.target_role.strip())
    return _detail(v)


@router.post("/{resume_id}/primary", response_model=ResumeOut)
async def make_primary(resume_id: uuid.UUID, db: DB, user: CurrentUser) -> ResumeOut:
    svc = ResumeService(db)
    uid = user.id
    await svc.set_primary(uid, resume_id)
    db.expire_all()
    return _resume_out(await svc.owned(uid, resume_id))


@router.post("/{resume_id}/reprocess", response_model=UploadResponse)
async def reprocess(resume_id: uuid.UUID, db: DB, user: CurrentUser) -> UploadResponse:
    svc = ResumeService(db)
    uid = user.id
    await svc.owned(uid, resume_id)
    mode = await dispatch_resume_processing(resume_id)
    db.expire_all()
    return UploadResponse(resume=_resume_out(await svc.owned(uid, resume_id)), processing=mode)  # type: ignore[arg-type]


@router.get("/{resume_id}/versions/{version_id}/export")
async def export(
    resume_id: uuid.UUID,
    version_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    format: Annotated[Literal["pdf", "docx"], Query()] = "pdf",  # noqa: A002
) -> Response:
    data, mime, filename = await ResumeService(db).export(user.id, resume_id, version_id, format)
    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


@router.delete("/{resume_id}", response_model=Message)
async def delete_resume(resume_id: uuid.UUID, db: DB, user: CurrentUser) -> Message:
    await ResumeService(db).delete(user.id, resume_id)
    return Message(message="Resume deleted")
