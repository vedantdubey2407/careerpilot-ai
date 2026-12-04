from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Skill


async def ensure_skills(db: AsyncSession, entries: list[tuple[str, str, str | None]]) -> dict[str, uuid.UUID]:
    """Upsert (name, display, category) rows into the shared skill table; return name -> id."""
    if not entries:
        return {}
    uniq = {n: (n, d, c) for n, d, c in entries}
    rows: list[dict] = [
        {"id": uuid.uuid4(), "name": n, "display_name": d, "category": c, "aliases": []} for n, d, c in uniq.values()
    ]
    await db.execute(insert(Skill).values(rows).on_conflict_do_nothing(index_elements=["name"]))
    res = await db.execute(select(Skill.name, Skill.id).where(Skill.name.in_(list(uniq))))
    return {n: i for n, i in res.all()}
