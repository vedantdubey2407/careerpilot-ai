"""Career documents: generate grounded drafts, edit, export as PDF or DOCX."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.deps import DB, CurrentUser
from app.middleware.rate_limit import rate_limiter
from app.models.enums import DocumentKind
from app.schemas.common import Message
from app.services import documents as svc

router = APIRouter(prefix="/documents", tags=["documents"])
_ai_limit = [Depends(rate_limiter("documents", "AI_RATE_LIMIT_PER_MINUTE"))]


class GenerateIn(BaseModel):
    kind: DocumentKind
    job_id: uuid.UUID | None = None
    application_id: uuid.UUID | None = None
    target_role: str | None = Field(default=None, max_length=200)
    project: str | None = Field(default=None, max_length=200)
    tone: Literal["professional", "warm", "concise"] = "professional"
    notes: str | None = Field(default=None, max_length=500, description="Your own extra facts or wishes")


class DocumentPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    content: str | None = Field(default=None, max_length=20000)


@router.get("/kinds")
async def kinds(user: CurrentUser) -> list[dict]:  # noqa: ARG001
    return [
        {"kind": k.value, "label": s["label"], "needs": s["needs"], "words": list(s["words"])}
        for k, s in svc.SPEC.items()
    ]


@router.get("")
async def list_documents(db: DB, user: CurrentUser, kind: DocumentKind | None = None) -> list[dict]:
    return [svc.serialize(d) for d in await svc.list_for_user(db, user.id, kind)]


@router.post("/generate", status_code=201, dependencies=_ai_limit)
async def generate(body: GenerateIn, db: DB, user: CurrentUser) -> dict:
    return svc.serialize(await svc.generate(db, user.id, body.model_dump()))


@router.get("/{doc_id}")
async def get_document(doc_id: uuid.UUID, db: DB, user: CurrentUser) -> dict:
    return svc.serialize(await svc.get(db, user.id, doc_id))


@router.patch("/{doc_id}")
async def update_document(doc_id: uuid.UUID, body: DocumentPatch, db: DB, user: CurrentUser) -> dict:
    return svc.serialize(await svc.update(db, user.id, doc_id, body.model_dump(exclude_unset=True)))


@router.delete("/{doc_id}", response_model=Message)
async def delete_document(doc_id: uuid.UUID, db: DB, user: CurrentUser) -> Message:
    await svc.delete(db, user.id, doc_id)
    return Message(message="Document deleted.")


@router.get("/{doc_id}/export")
async def export(
    doc_id: uuid.UUID, db: DB, user: CurrentUser, format: Literal["pdf", "docx"] = Query(default="pdf")
) -> Response:
    d = await svc.get(db, user.id, doc_id)
    data, name = svc.to_pdf(d) if format == "pdf" else svc.to_docx(d)
    media = (
        "application/pdf"
        if format == "pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})
