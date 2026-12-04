"""Remotive public API (https://github.com/remotive-com/remote-jobs-api).

Terms honoured: credit Remotive and link to each job's Remotive URL; fetch at most a few times a day
(REMOTIVE_MIN_INTERVAL_HOURS); no more than 2 requests/minute; never resubmit to other job sites.
Listings are delayed 24h by Remotive.
"""

from __future__ import annotations

import httpx

from app.config import get_settings
from app.integrations.jobs.base import FetchResult, ProviderError, RawJob, get_json, parse_iso

URL = "https://remotive.com/api/remote-jobs"


class RemotiveProvider:
    name = "remotive"
    attribution = "Remotive"
    request_gap_seconds = 31.0  # Remotive blocks more than 2 requests a minute

    def scopes(self) -> list[str]:
        return list(get_settings().REMOTIVE_CATEGORIES)

    async def fetch(self, client: httpx.AsyncClient, scope: str) -> FetchResult:
        data = await get_json(client, URL, {"category": scope}, retries=1)
        jobs_in = data.get("jobs") if isinstance(data, dict) else None
        if not isinstance(jobs_in, list):
            raise ProviderError("Remotive: unexpected response shape")
        out: list[RawJob] = []
        for j in jobs_in:
            if not j.get("id") or not j.get("title") or not j.get("url"):
                continue
            out.append(
                RawJob(
                    source=self.name,
                    external_id=str(j["id"]),
                    title=j["title"],
                    company=j.get("company_name") or "Unknown company",
                    url=j["url"],
                    description=j.get("description") or "",
                    location=j.get("candidate_required_location") or None,
                    posted_at=parse_iso(j.get("publication_date")),
                    work_mode_hint="remote",  # Remotive lists remote jobs only
                    employment_hint=j.get("job_type") or None,
                    category=j.get("category") or None,
                    tags=[t for t in j.get("tags") or [] if isinstance(t, str)],
                    salary_text=j.get("salary") or None,
                    raw={k: j.get(k) for k in ("id", "category", "job_type", "candidate_required_location", "salary")},
                )
            )
        return FetchResult(out, complete=True)
