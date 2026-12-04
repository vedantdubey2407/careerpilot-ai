from __future__ import annotations

from app.config import get_settings
from app.integrations.jobs.adzuna import AdzunaProvider
from app.integrations.jobs.arbeitnow import ArbeitnowProvider
from app.integrations.jobs.base import FetchResult, JobProvider, ProviderError, RawJob
from app.integrations.jobs.demo import DemoProvider
from app.integrations.jobs.greenhouse import GreenhouseProvider
from app.integrations.jobs.lever import LeverProvider
from app.integrations.jobs.remotive import RemotiveProvider

__all__ = ["ATTRIBUTION", "FetchResult", "JobProvider", "ProviderError", "RawJob", "all_providers", "enabled_providers"]

ATTRIBUTION = {
    "remotive": "Remotive",
    "arbeitnow": "Arbeitnow",
    "greenhouse": "Greenhouse job board",
    "lever": "Lever job board",
    "adzuna": "Adzuna",
    "demo": "Sample data (not real postings)",
}


def all_providers() -> list[JobProvider]:
    return [
        RemotiveProvider(),
        ArbeitnowProvider(),
        GreenhouseProvider(),
        LeverProvider(),
        AdzunaProvider(),
        DemoProvider(),
    ]


def enabled_providers() -> list[JobProvider]:
    s = get_settings()
    out: list[JobProvider] = []
    if s.REMOTIVE_ENABLED:
        out.append(RemotiveProvider())
    if s.ARBEITNOW_ENABLED:
        out.append(ArbeitnowProvider())
    if s.GREENHOUSE_BOARDS:
        out.append(GreenhouseProvider())
    if s.LEVER_COMPANIES:
        out.append(LeverProvider())
    if s.ADZUNA_APP_ID and s.ADZUNA_APP_KEY:
        out.append(AdzunaProvider())
    if s.DEMO_JOBS_ENABLED:
        out.append(DemoProvider())
    return out
