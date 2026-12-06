"""Long-term career memory (separate from conversation checkpoints).

- Consent: nothing is extracted or used unless the user turned memory on (`memory_consent`).
- Extraction: the LLM proposes facts from the user's latest message only. Each proposal must use an
  allowed category/key, quote its evidence verbatim from that message (provenance and a guard against
  invented facts), and clear a confidence floor. Assistant replies are never mined for memories.
- Conflict resolution: one active memory per (category, key). A different new value supersedes the
  old one (it becomes inactive with `valid_until` and `superseded_by_id`), so history is kept.
- Users can edit or delete any memory; edits are marked `user_edited` and are never overwritten by
  extraction with lower confidence.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.integrations.llm.client import LLMClient, LLMError, untrusted_block
from app.models import AgentMemory, UserProfile
from app.models.enums import EmploymentType, MemoryCategory, WorkMode
from app.utils.logging import get_logger

log = get_logger(__name__)
MIN_CONFIDENCE = 0.6

# Allowed keys per category. "list" values are stored in `structured["items"]`.
KEYS: dict[MemoryCategory, dict[str, Literal["text", "list"]]] = {
    MemoryCategory.job_preference: {
        "target_roles": "list",
        "preferred_locations": "list",
        "work_modes": "list",
        "employment_types": "list",
        "company_preferences": "text",
        "avoid": "text",
        "salary_expectation": "text",
    },
    MemoryCategory.career_goal: {"goal": "text", "timeline": "text"},
    MemoryCategory.profile: {"current_status": "text", "experience_summary": "text"},
    MemoryCategory.skills: {"learning_now": "list", "want_to_learn": "list", "strengths": "list"},
    MemoryCategory.learning_progress: {"completed": "list", "progress_note": "text"},
    MemoryCategory.interaction: {"response_style": "text"},
    MemoryCategory.application_context: {"note": "text"},
}
_ENUMS = {
    "work_modes": {m.value for m in WorkMode if m != WorkMode.unknown},
    "employment_types": {e.value for e in EmploymentType if e != EmploymentType.unknown},
}
_ALIASES = {
    "on-site": "onsite",
    "on site": "onsite",
    "office": "onsite",
    "wfh": "remote",
    "work from home": "remote",
    "full-time": "full_time",
    "full time": "full_time",
    "part-time": "part_time",
    "part time": "part_time",
    "intern": "internship",
}


class ProposedMemory(BaseModel):
    category: MemoryCategory
    key: str
    value: str = Field(max_length=300, description="Short statement of the fact, in the user's terms")
    items: list[str] = Field(default_factory=list, max_length=12, description="For list keys: the items")
    confidence: float = Field(ge=0, le=1)
    evidence: str = Field(max_length=300, description="Exact words from the user's message that state this")


class Extraction(BaseModel):
    memories: list[ProposedMemory] = Field(default_factory=list, max_length=8)


EXTRACT_SYSTEM = f"""You extract durable career facts that a user states about themselves, for a careers app.
Only extract what the user explicitly says about their own career: job preferences, goals, current status,
skills they are learning, learning progress, how they like answers, application context. Do NOT infer,
do NOT extract from questions alone, do NOT extract anything about health, religion, politics, family,
finances beyond salary expectations, or other people. Most messages contain nothing worth remembering:
then return an empty list.
Allowed categories and keys: { {c.value: list(k) for c, k in KEYS.items()} }.
work_modes items must be from {sorted(_ENUMS["work_modes"])};
employment_types items from {sorted(_ENUMS["employment_types"])}.
`evidence` must be copied verbatim from the user's message."""


@dataclass
class SavedMemory:
    id: uuid.UUID
    category: str
    key: str
    value: str
    items: list[str]
    superseded: uuid.UUID | None


def _norm_items(key: str, items: list[str]) -> list[str]:
    out: list[str] = []
    for raw in items:
        v = raw.strip()
        if not v:
            continue
        if key in _ENUMS:
            v = _ALIASES.get(v.lower(), v.lower().replace("-", "_").replace(" ", "_"))
            if v not in _ENUMS[key]:
                continue
        if v.lower() not in {o.lower() for o in out}:
            out.append(v[:80])
    return out


def validate(p: ProposedMemory, message: str) -> ProposedMemory | None:
    """Return a cleaned proposal, or None if it fails any rule."""
    kind = KEYS.get(p.category, {}).get(p.key)
    if kind is None or p.confidence < MIN_CONFIDENCE:
        return None
    ev = " ".join(p.evidence.split()).lower()
    if not ev or ev not in " ".join(message.split()).lower():
        return None  # the model must point at the user's own words
    if kind == "list":
        items = _norm_items(p.key, p.items)
        if not items:
            return None
        return p.model_copy(update={"items": items, "value": p.value.strip() or ", ".join(items)})
    if not p.value.strip():
        return None
    return p.model_copy(update={"items": [], "value": p.value.strip()})


class MemoryService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def consent(self, user_id: uuid.UUID) -> bool:
        v = (
            await self.db.execute(select(UserProfile.memory_consent).where(UserProfile.user_id == user_id))
        ).scalar_one_or_none()
        return bool(v)

    async def active(self, user_id: uuid.UUID, categories: list[MemoryCategory] | None = None) -> list[AgentMemory]:
        q = select(AgentMemory).where(AgentMemory.user_id == user_id, AgentMemory.is_active.is_(True))
        if categories:
            q = q.where(AgentMemory.category.in_(categories))
        return list((await self.db.execute(q.order_by(AgentMemory.category, AgentMemory.key))).scalars())

    async def list_all(self, user_id: uuid.UUID, include_history: bool) -> list[AgentMemory]:
        q = select(AgentMemory).where(AgentMemory.user_id == user_id)
        if not include_history:
            q = q.where(AgentMemory.is_active.is_(True))
        return list(
            (
                await self.db.execute(q.order_by(AgentMemory.category, AgentMemory.key, AgentMemory.valid_from.desc()))
            ).scalars()
        )

    async def for_prompt(self, user_id: uuid.UUID) -> str:
        """Compact, user-visible facts for agent context. Empty when consent is off."""
        if not await self.consent(user_id):
            return ""
        lines = [f"- [{m.category.value}/{m.key}] {m.value}" for m in await self.active(user_id)]
        return "\n".join(lines)

    async def job_preferences(self, user_id: uuid.UUID) -> dict[str, list[str]]:
        """Remembered job preferences (list keys only), used by matching. Empty when consent is off."""
        if not await self.consent(user_id):
            return {}
        out: dict[str, list[str]] = {}
        for m in await self.active(user_id, [MemoryCategory.job_preference]):
            items = (m.structured or {}).get("items") or []
            if items and KEYS[MemoryCategory.job_preference].get(m.key) == "list":
                out[m.key] = list(items)
        return out

    # ------------------------------------------------------------------ writes
    async def upsert(
        self,
        user_id: uuid.UUID,
        p: ProposedMemory,
        *,
        source_type: str,
        source_ref: str | None,
    ) -> SavedMemory | None:
        now = datetime.now(UTC)
        current = (
            await self.db.execute(
                select(AgentMemory).where(
                    AgentMemory.user_id == user_id,
                    AgentMemory.category == p.category,
                    AgentMemory.key == p.key,
                    AgentMemory.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if current is not None:
            same = current.value.strip().lower() == p.value.strip().lower() and sorted(
                i.lower() for i in (current.structured or {}).get("items", [])
            ) == sorted(i.lower() for i in p.items)
            if same:
                current.confidence = max(current.confidence, p.confidence)
                return None
            if current.user_edited and source_type != "user_edit" and p.confidence < 0.9:
                return None  # don't let a lukewarm extraction overwrite what the user set by hand
        mem = AgentMemory(
            user_id=user_id,
            category=p.category,
            key=p.key,
            value=p.value,
            structured={"items": p.items, "evidence": p.evidence} if p.items else {"evidence": p.evidence},
            source_type=source_type,
            source_ref=source_ref,
            confidence=p.confidence,
            valid_from=now,
            is_active=True,
            user_edited=source_type == "user_edit",
        )
        self.db.add(mem)
        await self.db.flush()
        superseded = None
        if current is not None:
            current.is_active = False
            current.valid_until = now
            current.superseded_by_id = mem.id
            superseded = current.id
        return SavedMemory(mem.id, p.category.value, p.key, p.value, p.items, superseded)

    async def extract_and_store(
        self, user_id: uuid.UUID, message: str, *, source_ref: str | None, client: LLMClient | None = None
    ) -> list[SavedMemory]:
        if not message.strip() or not await self.consent(user_id):
            return []
        try:
            res = await (client or LLMClient()).complete_json(
                feature="memory_extraction",
                system=EXTRACT_SYSTEM,
                user=untrusted_block("user message", message, 4000),
                schema=Extraction,
            )
        except LLMError as exc:
            log.warning("memory_extraction_failed", error=type(exc).__name__)
            return []
        saved: list[SavedMemory] = []
        rejected = 0
        for p in res.data.memories:
            ok = validate(p, message)
            if ok is None:
                rejected += 1
                continue
            s = await self.upsert(user_id, ok, source_type="chat", source_ref=source_ref)
            if s:
                saved.append(s)
        await self.db.commit()
        log.info("memory_extracted", saved=len(saved), rejected=rejected)
        return saved

    async def edit(self, user_id: uuid.UUID, memory_id: uuid.UUID, value: str, items: list[str] | None) -> AgentMemory:
        m = await self.db.get(AgentMemory, memory_id)
        if m is None or m.user_id != user_id or not m.is_active:
            raise NotFoundError("Memory not found.")
        kind = KEYS.get(m.category, {}).get(m.key, "text")
        clean = _norm_items(m.key, items or []) if kind == "list" else []
        p = ProposedMemory(
            category=m.category,
            key=m.key,
            value=value.strip() or ", ".join(clean),
            items=clean,
            confidence=1.0,
            evidence="(edited by you)",
        )
        saved = await self.upsert(user_id, p, source_type="user_edit", source_ref=str(m.id))
        await self.db.commit()
        if saved is None:
            return m
        new = await self.db.get(AgentMemory, saved.id)
        assert new is not None
        return new

    async def delete(self, user_id: uuid.UUID, memory_id: uuid.UUID) -> None:
        m = await self.db.get(AgentMemory, memory_id)
        if m is None or m.user_id != user_id:
            raise NotFoundError("Memory not found.")
        # Deleting removes the fact and its superseded history for that key.
        await self.db.execute(
            delete(AgentMemory).where(
                AgentMemory.user_id == user_id, AgentMemory.category == m.category, AgentMemory.key == m.key
            )
        )
        await self.db.commit()

    async def delete_all(self, user_id: uuid.UUID) -> int:
        res = await self.db.execute(delete(AgentMemory).where(AgentMemory.user_id == user_id))
        await self.db.commit()
        return int(getattr(res, "rowcount", 0) or 0)
