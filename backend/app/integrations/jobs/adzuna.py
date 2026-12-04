"""Adzuna search API (https://developer.adzuna.com). Requires ADZUNA_APP_ID and ADZUNA_APP_KEY.

The best source here for India (country "in") and Bengaluru. Search results contain only a
description *snippet*, so skill extraction from Adzuna jobs is partial; each job links to the full
posting. Adzuna salaries flagged `salary_is_predicted` are stored as estimates and labelled in the UI.
"""

from __future__ import annotations

import httpx

from app.config import get_settings
from app.integrations.jobs.base import FetchResult, ProviderError, RawJob, get_json, parse_iso

BASE = "https://api.adzuna.com/v1/api/jobs"
CURRENCY = {
    "in": "INR",
    "gb": "GBP",
    "us": "USD",
    "de": "EUR",
    "fr": "EUR",
    "nl": "EUR",
    "au": "AUD",
    "ca": "CAD",
    "sg": "SGD",
}


class AdzunaProvider:
    name = "adzuna"
    attribution = "Adzuna"
    request_gap_seconds = 3.0

    def scopes(self) -> list[str]:
        s = get_settings()
        if not (s.ADZUNA_APP_ID and s.ADZUNA_APP_KEY):
            return []
        return list(s.ADZUNA_QUERIES)

    async def fetch(self, client: httpx.AsyncClient, scope: str) -> FetchResult:
        s = get_settings()
        assert s.ADZUNA_APP_KEY is not None
        what, _, where = scope.partition("|")
        country = s.ADZUNA_COUNTRY.lower()
        out: list[RawJob] = []
        for page in range(1, s.ADZUNA_MAX_PAGES + 1):
            params = {
                "app_id": s.ADZUNA_APP_ID,
                "app_key": s.ADZUNA_APP_KEY.get_secret_value(),
                "what": what.strip(),
                "results_per_page": 50,
                "max_days_old": 30,
                "sort_by": "date",
                "content-type": "application/json",
            }
            if where.strip():
                params["where"] = where.strip()
            data = await get_json(client, f"{BASE}/{country}/search/{page}", params)
            rows = data.get("results") if isinstance(data, dict) else None
            if not isinstance(rows, list):
                raise ProviderError("Adzuna: unexpected response shape")
            for j in rows:
                if not j.get("id") or not j.get("title") or not j.get("redirect_url"):
                    continue
                predicted = str(j.get("salary_is_predicted", "0")) == "1"
                emp = " ".join(x for x in [j.get("contract_time"), j.get("contract_type")] if x) or None
                out.append(
                    RawJob(
                        source=self.name,
                        external_id=str(j["id"]),
                        title=j["title"],
                        company=(j.get("company") or {}).get("display_name") or "Unknown company",
                        url=j["redirect_url"],
                        description=j.get("description") or "",
                        description_is_html=False,
                        description_is_snippet=True,
                        location=(j.get("location") or {}).get("display_name") or None,
                        posted_at=parse_iso(j.get("created")),
                        employment_hint=emp,
                        category=(j.get("category") or {}).get("label") or None,
                        salary_min=j.get("salary_min"),
                        salary_max=j.get("salary_max"),
                        salary_currency=CURRENCY.get(country) if j.get("salary_min") or j.get("salary_max") else None,
                        salary_period="year" if j.get("salary_min") or j.get("salary_max") else None,
                        salary_is_estimated=predicted,
                        raw={"id": j["id"], "area": (j.get("location") or {}).get("area"), "query": scope},
                    )
                )
            if len(rows) < 50:
                break
        # Search results are a slice of the market, never the full list: no expiry from absence.
        return FetchResult(out, complete=False)
