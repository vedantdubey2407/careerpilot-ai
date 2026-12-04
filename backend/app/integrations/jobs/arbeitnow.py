"""Arbeitnow free job board API (https://www.arbeitnow.com/api/job-board-api).

Europe/remote focused, mostly sourced from employers' ATSs. Paginated via `links.next`.
Arbeitnow asks commercial users to contact them; see docs/DEPLOYMENT.md.
"""

from __future__ import annotations

import httpx

from app.config import get_settings
from app.integrations.jobs.base import FetchResult, ProviderError, RawJob, from_epoch, get_json

URL = "https://www.arbeitnow.com/api/job-board-api"


class ArbeitnowProvider:
    name = "arbeitnow"
    attribution = "Arbeitnow"
    request_gap_seconds = 1.0

    def scopes(self) -> list[str]:
        return ["all"]

    async def fetch(self, client: httpx.AsyncClient, scope: str) -> FetchResult:  # noqa: ARG002
        max_pages = get_settings().ARBEITNOW_MAX_PAGES
        out: list[RawJob] = []
        url: str | None = URL
        page = 0
        complete = False
        while url and page < max_pages:
            data = await get_json(client, url)
            rows = data.get("data") if isinstance(data, dict) else None
            if not isinstance(rows, list):
                raise ProviderError("Arbeitnow: unexpected response shape")
            for j in rows:
                if not j.get("slug") or not j.get("title") or not j.get("url"):
                    continue
                types = [t for t in j.get("job_types") or [] if isinstance(t, str)]
                out.append(
                    RawJob(
                        source=self.name,
                        external_id=j["slug"],
                        title=j["title"],
                        company=j.get("company_name") or "Unknown company",
                        url=j["url"],
                        description=j.get("description") or "",
                        location=j.get("location") or None,
                        posted_at=from_epoch(j.get("created_at")),
                        work_mode_hint="remote" if j.get("remote") is True else None,
                        employment_hint=", ".join(types) or None,
                        tags=[t for t in j.get("tags") or [] if isinstance(t, str)],
                        raw={"slug": j["slug"], "remote": j.get("remote"), "job_types": types},
                    )
                )
            page += 1
            url = (data.get("links") or {}).get("next")
            complete = url is None
        # Only a full walk of every page proves a missing job was taken down.
        return FetchResult(out, complete=complete)
