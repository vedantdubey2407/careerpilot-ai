"""API latency benchmark (in-process, so it measures the app and database, not the network).

    python -m app.evaluation.performance [--n 20]

Creates a temporary user with a synthetic profile (deleted afterwards), refreshes its matches once, then
times each endpoint n times and reports median and 95th-percentile latency. Also reports the market
statistics cache: first (cold) request versus later (warm) ones. Results depend on how many postings
are in the database, which is printed with them.
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import time
import uuid

import httpx
from sqlalchemy import func, select

from app.database.session import dispose_engine, get_sessionmaker
from app.models import Job, User
from app.services.career import market

PROFILE = {
    "location": "Bengaluru, India",
    "summary": "Final-year computer science student building Python backends.",
    "education": [{"institution": "Synthetic Institute of Technology", "degree": "B.E.", "graduation_year": 2027}],
    "experience": [
        {
            "company": "Synthetic Labs",
            "title": "Backend Intern",
            "start": "Jun 2025",
            "end": "Aug 2025",
            "bullets": ["Built REST APIs with FastAPI and PostgreSQL"],
        }
    ],
    "projects": [{"name": "Job tracker", "technologies": ["Python", "FastAPI", "PostgreSQL", "Docker"]}],
    "skills": ["Python", "FastAPI", "PostgreSQL", "Docker", "Git", "SQL", "Redis"],
}
PREFS = {
    "target_roles": ["Backend Developer"],
    "preferred_locations": ["Bengaluru"],
    "work_modes": ["onsite", "hybrid", "remote"],
    "employment_types": ["internship", "full_time"],
}
ENDPOINTS = [
    ("GET", "/api/v1/jobs?q=python+backend+bengaluru&page_size=20", "Job search (hybrid)"),
    ("GET", "/api/v1/jobs?q=machine+learning+intern&page_size=20", "Job search, another query"),
    ("GET", "/api/v1/recommendations?page_size=20", "Matches list"),
    ("GET", "/api/v1/career/skill-gaps?role=backend+developer", "Skill gaps"),
    ("GET", "/api/v1/career/market?role=backend+developer", "Market insights"),
    ("GET", "/api/v1/analytics", "Analytics"),
    ("GET", "/api/v1/applications", "Application tracker"),
    ("GET", "/api/v1/profile", "Profile"),
]


def pct(v: list[float], p: float) -> float:
    s = sorted(v)
    return round(s[max(0, min(len(s) - 1, round(p * (len(s) - 1))))], 1)


async def run(n: int = 20) -> str:
    import os

    from app.config import get_settings
    from app.main import create_app

    # The benchmark fires ~170 requests as one user; lift the per-user API rate limit for this process only.
    os.environ["API_RATE_LIMIT_PER_MINUTE"] = "1000000"
    get_settings.cache_clear()

    app = create_app()
    email = f"perf-{uuid.uuid4().hex[:8]}@example.com"
    async with get_sessionmaker()() as db:
        postings = (await db.execute(select(func.count(Job.id)).where(Job.is_active.is_(True)))).scalar_one()
    lines: list[str] = []
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://perf") as c,
    ):
        await c.post("/api/v1/auth/register", json={"email": email, "password": "Perf-Test-2026!", "full_name": "Perf"})
        tok = (await c.post("/api/v1/auth/login", json={"email": email, "password": "Perf-Test-2026!"})).json()
        h = {"Authorization": f"Bearer {tok['access_token']}"}
        try:
            await c.patch("/api/v1/profile/candidate", headers=h, json=PROFILE)
            await c.patch("/api/v1/profile/preferences", headers=h, json=PREFS)
            # First refresh in a fresh process includes loading the embedding model; later ones don't.
            gens, stages = [], []
            for _ in range(3):
                t = time.perf_counter()
                r = await c.post("/api/v1/recommendations/generate", headers=h)
                gens.append((time.perf_counter() - t) * 1000)
                stages.append(r.json().get("timings_ms", {}))

            market.clear_cache()
            t = time.perf_counter()
            await c.get("/api/v1/career/market?role=backend+developer", headers=h)
            cold = (time.perf_counter() - t) * 1000

            lines += [
                f"API latency, in-process, {postings:,} active postings, n={n} per endpoint",
                "",
                "| Endpoint | Median ms | p95 ms |",
                "|---|---|---|",
            ]
            for method, url, label in ENDPOINTS:
                times = []
                for _ in range(n):
                    t = time.perf_counter()
                    r = await c.request(method, url, headers=h)
                    times.append((time.perf_counter() - t) * 1000)
                    assert r.status_code == 200, (url, r.status_code, r.text[:200])
                lines.append(f"| {label} | {round(statistics.median(times), 1)} | {pct(times, 0.95)} |")
            warm: list[float] = []
            for _ in range(n):
                t = time.perf_counter()
                await c.get("/api/v1/career/market?role=backend+developer", headers=h)
                warm.append((time.perf_counter() - t) * 1000)
            lines += [
                "",
                f"Match generation: first refresh {round(gens[0])} ms (includes loading the embedding model in this "
                f"process), then {round(gens[1])} ms and {round(gens[2])} ms",
                "  stages, first refresh (ms): " + ", ".join(f"{k} {v}" for k, v in stages[0].items()),
                "  stages, last refresh (ms):  " + ", ".join(f"{k} {v}" for k, v in stages[-1].items()),
                f"Market statistics cache: first request {round(cold, 1)} ms (loads every posting's skills), "
                f"later requests median {round(statistics.median(warm), 1)} ms "
                f"({round(cold / max(statistics.median(warm), 0.1), 1)}x faster).",
            ]
        finally:
            async with get_sessionmaker()() as db:
                u = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
                if u is not None:
                    await db.delete(u)
                    await db.commit()
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20)
    a = ap.parse_args()

    import logging

    from app.utils.logging import configure_logging

    configure_logging("WARNING", json=False)
    logging.getLogger("httpx").setLevel(logging.WARNING)

    async def go() -> None:
        try:
            print(await run(a.n))
        finally:
            await dispose_engine()

    asyncio.run(go())


if __name__ == "__main__":
    main()
