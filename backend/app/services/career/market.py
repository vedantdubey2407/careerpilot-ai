"""Market insights from the job postings this instance has collected.

Every figure is a count over a named sample ("38 of 120 matching postings"), never a claim about the whole
job market. Below MIN_SAMPLE postings the numbers are still shown but flagged as too few to generalise.
Trends compare two equal time windows by posting date and are reported only when both windows hold enough
postings; otherwise the response says why there is no trend.
"""

from __future__ import annotations

import re
import time
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import combinations

from sqlalchemy import and_, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import Job, JobSkill, Skill
from app.models.enums import SkillImportance, WorkMode
from app.services.matching.scorer import LOCATION_SYNONYMS, _places, _role_tokens
from app.services.skills.taxonomy import RoleProfile, get_taxonomy

MIN_SAMPLE = 20  # fewer matching postings than this: shown, but flagged as too few to generalise
TOP_SKILLS = 25
TREND_WINDOW_DAYS = 28
TREND_MIN_PER_WINDOW = 30
TREND_MIN_SHIFT = 0.05  # five percentage points
TREND_MIN_COUNT = 5
COMBO_MIN_SUPPORT = 3

# Aliases too generic to identify a role from a job title on their own.
GENERIC_TITLE_ALIASES = {"software engineer", "software developer"}


@dataclass(frozen=True)
class PostingSkill:
    name: str
    display: str
    category: str | None
    importance: SkillImportance


@dataclass
class Posting:
    id: uuid.UUID
    title: str
    location: str | None
    country: str | None
    work_mode: WorkMode
    source: str
    active: bool
    dated: datetime  # posted_at, else first retrieved
    skills: list[PostingSkill] = field(default_factory=list)


def _visible_all():
    """Non-duplicate, non-demo postings, including expired ones (used for trends)."""
    s = get_settings()
    return and_(Job.duplicate_of_id.is_(None), Job.is_demo.is_(False) if not s.DEMO_JOBS_ENABLED else literal(True))


_cache: dict[str, tuple[tuple, float, list[Posting]]] = {}
# Computed statistics per (role, location). Not personal: the same for every user, so safe to share.
_results: dict[tuple, dict] = {}
_counts: dict[tuple, tuple[int, Counter, Counter]] = {}
CACHE_TTL_S = 600


async def load_postings(db: AsyncSession) -> list[Posting]:
    """All visible postings with their skills. Cached in-process, invalidated when the jobs table changes."""
    fp_row = (
        await db.execute(
            select(func.count(Job.id), func.max(Job.updated_at), func.max(Job.last_seen_at)).where(_visible_all())
        )
    ).one()
    fp = (fp_row[0], fp_row[1], fp_row[2], get_settings().DEMO_JOBS_ENABLED)
    hit = _cache.get("all")
    if hit and hit[0] == fp and time.monotonic() - hit[1] < CACHE_TTL_S:
        return hit[2]
    _results.clear()  # postings changed (or the cache expired): computed statistics are stale too
    _counts.clear()
    rows = await db.execute(
        select(
            Job.id,
            Job.title,
            Job.location,
            Job.country,
            Job.work_mode,
            Job.source,
            Job.is_active,
            func.coalesce(Job.posted_at, Job.retrieved_at),
        ).where(_visible_all())
    )
    postings = {r[0]: Posting(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7]) for r in rows.all()}
    srows = await db.execute(
        select(JobSkill.job_id, Skill.name, Skill.display_name, Skill.category, JobSkill.importance)
        .join(Skill, Skill.id == JobSkill.skill_id)
        .join(Job, Job.id == JobSkill.job_id)
        .where(_visible_all())
    )
    for jid, name, disp, cat, imp in srows.all():
        if (p := postings.get(jid)) is not None:
            p.skills.append(PostingSkill(name, disp, cat, imp))
    out = list(postings.values())
    _cache["all"] = (fp, time.monotonic(), out)
    return out


def clear_cache() -> None:
    _cache.clear()
    _results.clear()
    _counts.clear()


def _key(role: str | None, location: str | None) -> tuple:
    return ((role or "").strip().lower(), (location or "").strip().lower())


async def role_counts(db: AsyncSession, role: str, location: str | None) -> tuple[int, Counter, Counter]:
    """(matching active postings, postings per skill, postings requiring each skill) for a role, cached."""
    postings = await load_postings(db)
    k = _key(role, location)
    if k not in _counts:
        rf, lf = role_filter(role), location_filter(location)
        sample = [p for p in postings if p.active and rf.match(p.title) and lf(p)]
        any_c, req_c, _ = skill_counts(sample)
        _counts[k] = (len(sample), any_c, req_c)
    return _counts[k]


# ---------------------------------------------------------------- filters
def _norm(t: str) -> str:
    return re.sub(r"[\s\-_/]+", " ", t.lower()).strip()


@dataclass
class RoleFilter:
    label: str
    profile: RoleProfile | None
    match: Callable[[str], bool]


def role_filter(role: str) -> RoleFilter:
    """Which job titles count as this role. Known roles use their name and specific aliases; other roles
    need every meaningful word of the role in the title."""
    prof = get_taxonomy().role(role)
    if prof is not None:
        phrases = {_norm(prof.name), *(_norm(a) for a in prof.aliases)} - GENERIC_TITLE_ALIASES
        pats = [re.compile(rf"\b{re.escape(p)}\b") for p in phrases if p]
        return RoleFilter(prof.name, prof, lambda title: any(p.search(_norm(title)) for p in pats))
    want = _role_tokens(role)
    if not want:
        return RoleFilter(role, None, lambda title: False)
    return RoleFilter(role.strip(), None, lambda title: want <= _role_tokens(title))


def location_filter(location: str | None) -> Callable[[Posting], bool]:
    if not location or not location.strip():
        return lambda p: True
    loc = location.strip().lower()
    if loc == "remote":
        return lambda p: p.work_mode == WorkMode.remote
    names = _places(loc)

    def ok(p: Posting) -> bool:
        if p.country and p.country.lower() == loc:
            return True
        blob = (p.location or "").lower()
        return any(re.search(rf"\b{re.escape(n)}\b", blob) for n in names)

    return ok


# ---------------------------------------------------------------- aggregation
def _city(location: str | None) -> str | None:
    if not location:
        return None
    first = re.split(r"[,;|/(]", location)[0].strip()
    if not first:
        return None
    low = first.lower()
    for key, names in LOCATION_SYNONYMS.items():
        if low in names or low == key:
            return key.title() if key != "delhi ncr" else "Delhi NCR"
    return first[:60]


def _window(postings: list[Posting]) -> dict:
    if not postings:
        return {"from": None, "to": None}
    ds = [p.dated for p in postings]
    return {"from": min(ds).date().isoformat(), "to": max(ds).date().isoformat()}


def skill_counts(postings: list[Posting]) -> tuple[Counter, Counter, dict[str, PostingSkill]]:
    """Postings mentioning each skill (required or preferred or mentioned), and postings requiring it."""
    any_c: Counter = Counter()
    req_c: Counter = Counter()
    meta: dict[str, PostingSkill] = {}
    for p in postings:
        seen: dict[str, PostingSkill] = {}
        for s in p.skills:
            seen.setdefault(s.name, s)
            if s.importance == SkillImportance.required:
                seen[s.name] = s
        for name, s in seen.items():
            any_c[name] += 1
            meta.setdefault(name, s)
            if s.importance == SkillImportance.required:
                req_c[name] += 1
    return any_c, req_c, meta


def _trends(all_postings: list[Posting], keep: Callable[[Posting], bool]) -> dict:
    sample = [p for p in all_postings if keep(p)]
    if not sample:
        return {"available": False, "reason": "No postings to compare."}
    newest = max(p.dated for p in sample)
    cut = newest - timedelta(days=TREND_WINDOW_DAYS)
    prev_cut = cut - timedelta(days=TREND_WINDOW_DAYS)
    recent = [p for p in sample if p.dated > cut]
    before = [p for p in sample if prev_cut < p.dated <= cut]
    base = {
        "window_days": TREND_WINDOW_DAYS,
        "recent": {"postings": len(recent), **_window(recent)},
        "previous": {"postings": len(before), **_window(before)},
    }
    if len(recent) < TREND_MIN_PER_WINDOW or len(before) < TREND_MIN_PER_WINDOW:
        return {
            "available": False,
            "reason": (
                f"Trends need at least {TREND_MIN_PER_WINDOW} postings in each of two {TREND_WINDOW_DAYS}-day "
                f"windows; there are {len(recent)} recent and {len(before)} earlier."
            ),
            **base,
        }
    rc, _, meta = skill_counts(recent)
    bc, _, meta_b = skill_counts(before)
    meta = {**meta_b, **meta}
    rising, falling = [], []
    for name in set(rc) | set(bc):
        a, b = rc[name] / len(recent), bc[name] / len(before)
        row = {
            "skill": name,
            "display": meta[name].display,
            "recent_share": round(a, 3),
            "previous_share": round(b, 3),
            "recent_postings": rc[name],
            "previous_postings": bc[name],
        }
        if a - b >= TREND_MIN_SHIFT and rc[name] >= TREND_MIN_COUNT:
            rising.append(row)
        elif b - a >= TREND_MIN_SHIFT and bc[name] >= TREND_MIN_COUNT:
            falling.append(row)
    rising.sort(key=lambda r: r["previous_share"] - r["recent_share"])
    falling.sort(key=lambda r: r["recent_share"] - r["previous_share"])
    return {
        "available": True,
        "reason": "Compares postings by the date they were first published or collected, including closed ones.",
        "rising": rising[:8],
        "falling": falling[:8],
        **base,
    }


def caveat(n: int, total: int, label: str) -> str:
    if n == 0:
        return f"None of the {total} postings collected so far match {label}."
    base = f"Based on {n} {label} posting{'s' if n != 1 else ''} collected by CareerPilot, not the whole job market."
    if n < MIN_SAMPLE:
        base += f" That's fewer than {MIN_SAMPLE}, so treat the shares as anecdotal."
    return base


async def insights(db: AsyncSession, role: str | None = None, location: str | None = None) -> dict:
    postings = await load_postings(db)
    k = _key(role, location)
    if k in _results:
        return _results[k]
    out = _insights(postings, role, location)
    _results[k] = out
    return out


def _insights(postings: list[Posting], role: str | None, location: str | None) -> dict:
    active = [p for p in postings if p.active]
    rf = role_filter(role) if role else None
    lf = location_filter(location)

    def keep(p: Posting) -> bool:
        return (rf is None or rf.match(p.title)) and lf(p)

    sample = [p for p in active if keep(p)]
    n = len(sample)
    any_c, req_c, meta = skill_counts(sample)
    top = [name for name, _ in any_c.most_common(TOP_SKILLS)]
    skills = [
        {
            "skill": name,
            "display": meta[name].display,
            "category": meta[name].category,
            "postings": any_c[name],
            "share": round(any_c[name] / n, 3) if n else 0.0,
            "required_postings": req_c[name],
        }
        for name in top
    ]
    pair_c: Counter = Counter()
    top15 = set(top[:15])
    for p in sample:
        names = sorted({s.name for s in p.skills} & top15)
        pair_c.update(combinations(names, 2))
    combos = [
        {
            "skills": [meta[a].display, meta[b].display],
            "postings": c,
            "share": round(c / n, 3),
        }
        for (a, b), c in pair_c.most_common(10)
        if c >= COMBO_MIN_SUPPORT
    ]
    cities = Counter(c for p in sample if p.work_mode != WorkMode.remote and (c := _city(p.location)))
    modes = Counter(p.work_mode.value for p in sample)
    label_parts = [rf.label if rf else "all"]
    if location:
        label_parts.append(f"in {location.strip()}" if location.strip().lower() != "remote" else "remote")
    label = " ".join(label_parts)
    return {
        "role": rf.label if rf else None,
        "role_known": bool(rf and rf.profile),
        "location": location.strip() if location else None,
        "sample_size": n,
        "total_active_postings": len(active),
        "sufficient": n >= MIN_SAMPLE,
        "min_sample": MIN_SAMPLE,
        "window": _window(sample),
        "sources": dict(Counter(p.source for p in sample).most_common()),
        "skills": skills,
        "combinations": combos,
        "locations": [{"location": c, "postings": k} for c, k in cities.most_common(8)],
        "work_modes": {m.value: modes.get(m.value, 0) for m in WorkMode},
        "trends": _trends([p for p in postings], keep),
        "caveat": caveat(n, len(active), label),
        "generated_at": datetime.now(UTC).isoformat(),
    }


async def role_sample_sizes(db: AsyncSession, roles: list[str], location: str | None = None) -> dict[str, int]:
    postings = [p for p in await load_postings(db) if p.active]
    lf = location_filter(location)
    out = {}
    for r in roles:
        rf = role_filter(r)
        out[r] = sum(1 for p in postings if rf.match(p.title) and lf(p))
    return out
