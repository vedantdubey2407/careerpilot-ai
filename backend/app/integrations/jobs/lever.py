"""Lever public Postings API (https://github.com/lever/postings-api).

No key needed. One site per company: LEVER_COMPANIES=site1,site2. Some sites live on the EU instance
(api.eu.lever.co); it is tried when the global instance returns 404.
"""

from __future__ import annotations

import httpx

from app.config import get_settings
from app.integrations.jobs.base import FetchResult, ProviderError, RawJob, from_epoch, get_json

HOSTS = ["https://api.lever.co/v0/postings", "https://api.eu.lever.co/v0/postings"]
PAGE = 100


class LeverProvider:
    name = "lever"
    attribution = "the company's Lever job board"
    request_gap_seconds = 1.0

    def scopes(self) -> list[str]:
        return list(get_settings().LEVER_COMPANIES)

    async def fetch(self, client: httpx.AsyncClient, scope: str) -> FetchResult:
        last: ProviderError | None = None
        for host in HOSTS:
            try:
                return await self._fetch_host(client, host, scope)
            except ProviderError as exc:
                last = exc
                if "not found" not in str(exc):
                    raise
        raise last or ProviderError(f"Lever {scope}: not found")

    async def _fetch_host(self, client: httpx.AsyncClient, host: str, scope: str) -> FetchResult:
        out: list[RawJob] = []
        skip = 0
        while True:
            rows = await get_json(client, f"{host}/{scope}", {"mode": "json", "skip": skip, "limit": PAGE})
            if not isinstance(rows, list):
                raise ProviderError(f"Lever {scope}: unexpected response shape")
            for p in rows:
                if not p.get("id") or not p.get("text") or not p.get("hostedUrl"):
                    continue
                cats = p.get("categories") or {}
                lists = "".join(
                    f"<h3>{x.get('text', '')}</h3><ul>{x.get('content', '')}</ul>" for x in p.get("lists") or []
                )
                desc = (p.get("description") or "") + lists + (p.get("additional") or "")
                sal = p.get("salaryRange") or {}
                period = {"per-year-salary": "year", "per-month-salary": "month", "per-hour-wage": "hour"}.get(
                    sal.get("interval") or ""
                )
                out.append(
                    RawJob(
                        source=self.name,
                        external_id=f"{scope}:{p['id']}",
                        title=p["text"],
                        company=scope.replace("-", " ").title(),
                        url=p["hostedUrl"],
                        description=desc or p.get("descriptionPlain") or "",
                        location=cats.get("location") or None,
                        posted_at=from_epoch(p.get("createdAt"), millis=True),
                        work_mode_hint=p.get("workplaceType") or None,
                        employment_hint=cats.get("commitment") or None,
                        category=cats.get("team") or cats.get("department") or None,
                        salary_min=sal.get("min"),
                        salary_max=sal.get("max"),
                        salary_currency=sal.get("currency"),
                        salary_period=period,
                        raw={
                            "site": scope,
                            "id": p["id"],
                            "country": p.get("country"),
                            "allLocations": cats.get("allLocations"),
                        },
                    )
                )
            if len(rows) < PAGE:
                return FetchResult(out, complete=True)
            skip += PAGE
