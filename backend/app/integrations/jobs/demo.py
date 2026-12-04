"""Explicitly labelled sample dataset (DEMO_JOBS_ENABLED=true).

For offline demos and end-to-end tests only. Every company here is invented, every URL points to
example.com, rows are stored with is_demo=True, and the UI marks them "Sample". Never enable this
alongside real providers in production.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

from app.integrations.jobs.base import FetchResult, RawJob

_PATH = Path(__file__).with_name("demo_jobs.json")


class DemoProvider:
    name = "demo"
    attribution = "CareerPilot sample data (not a real posting)"
    request_gap_seconds = 0.0

    def scopes(self) -> list[str]:
        return ["sample"]

    async def fetch(self, client: httpx.AsyncClient, scope: str) -> FetchResult:  # noqa: ARG002
        data = json.loads(await asyncio.to_thread(_PATH.read_text))
        now = datetime.now(UTC)
        out = []
        for j in data["jobs"]:
            sal = j.get("salary") or {}
            out.append(
                RawJob(
                    source=self.name,
                    external_id=j["id"],
                    title=j["title"],
                    company=j["company"],
                    url=j["url"],
                    description=j["description"],
                    location=j["location"],
                    posted_at=now - timedelta(days=j["days_ago"]),
                    work_mode_hint=j["work_mode"],
                    employment_hint=j["employment"],
                    salary_min=sal.get("min"),
                    salary_max=sal.get("max"),
                    salary_currency=sal.get("currency"),
                    salary_period=sal.get("period"),
                    raw={"sample": True},
                )
            )
        return FetchResult(out, complete=True)
