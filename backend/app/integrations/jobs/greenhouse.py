"""Greenhouse public Job Board API (https://developers.greenhouse.io/job-board.html).

Read access needs no key. One board per company: GREENHOUSE_BOARDS=token1,token2.
`content` is HTML-escaped and is unescaped during normalisation. The list response has no original
publish date; `updated_at` is kept in `raw` and posted_at is left empty rather than guessed.
"""

from __future__ import annotations

import html
import re

import httpx

from app.config import get_settings
from app.integrations.jobs.base import FetchResult, ProviderError, RawJob, get_json

BASE = "https://boards-api.greenhouse.io/v1/boards"


class GreenhouseProvider:
    name = "greenhouse"
    attribution = "the company's Greenhouse job board"
    request_gap_seconds = 1.0

    def scopes(self) -> list[str]:
        return list(get_settings().GREENHOUSE_BOARDS)

    async def fetch(self, client: httpx.AsyncClient, scope: str) -> FetchResult:
        data = await get_json(client, f"{BASE}/{scope}/jobs", {"content": "true"})
        rows = data.get("jobs") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise ProviderError(f"Greenhouse {scope}: unexpected response shape")
        company = _company_name(data, scope)
        out: list[RawJob] = []
        for j in rows:
            if not j.get("id") or not j.get("title") or not j.get("absolute_url"):
                continue
            depts = [d.get("name") for d in j.get("departments") or [] if d.get("name")]
            out.append(
                RawJob(
                    source=self.name,
                    external_id=f"{scope}:{j['id']}",
                    title=j["title"],
                    company=company,
                    url=j["absolute_url"],
                    description=html.unescape(j.get("content") or ""),
                    location=(j.get("location") or {}).get("name") or None,
                    posted_at=None,
                    category=depts[0] if depts else None,
                    raw={
                        "board": scope,
                        "id": j["id"],
                        "updated_at": j.get("updated_at"),
                        "offices": [o.get("location") or o.get("name") for o in j.get("offices") or []],
                    },
                )
            )
        return FetchResult(out, complete=True)


def _company_name(data: dict, scope: str) -> str:
    # The jobs endpoint has no company name; use `company_name` when present (some boards include it),
    # else a readable form of the board token.
    for j in data.get("jobs") or []:
        if isinstance(j.get("company_name"), str) and j["company_name"].strip():
            # Some boards name themselves "Rubrik Job Board" / "Acme Careers"; keep the company.
            name = re.sub(r"\s*[-–|]?\s*(job board|careers?|jobs)$", "", j["company_name"].strip(), flags=re.I)
            return name or j["company_name"].strip()
    return scope.replace("-", " ").replace("_", " ").title()
