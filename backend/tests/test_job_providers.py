"""Provider connectors (contract tests against recorded response shapes) and normalisation."""

from __future__ import annotations

import httpx
import pytest

from app.integrations.jobs.base import ProviderError, get_json, http_client
from app.models.enums import EmploymentType, ExperienceLevel, SkillImportance, WorkMode
from app.services.jobs.normalize import (
    classify_employment,
    classify_experience,
    classify_work_mode,
    dedupe_hash,
    extract_skills,
    html_to_text,
    normalize,
    parse_salary_text,
)
from tests.fixtures import provider_responses as R

pytestmark = pytest.mark.asyncio


async def _fetch(provider, scope):
    async with http_client() as c:
        return await provider.fetch(c, scope)


class TestProviders:
    async def test_remotive(self, provider_http):
        from app.integrations.jobs.remotive import RemotiveProvider

        provider_http({"remotive.com/api/remote-jobs": R.REMOTIVE})
        res = await _fetch(RemotiveProvider(), "software-dev")
        assert res.complete and len(res.jobs) == 2
        j = normalize(res.jobs[0])
        assert j.url.startswith("https://remotive.com/")  # link back required by Remotive's terms
        assert j.work_mode == WorkMode.remote and j.employment_type == EmploymentType.full_time
        assert (j.salary_min, j.salary_max, j.salary_currency) == (40000.0, 55000.0, "USD")
        assert j.skills["python"] == SkillImportance.required
        assert j.skills["kubernetes"] == SkillImportance.preferred
        assert j.min_years == 3 and j.country == "India"
        assert normalize(res.jobs[1]).employment_type == EmploymentType.internship

    async def test_arbeitnow_follows_pagination(self, provider_http, settings_env):
        from app.integrations.jobs.arbeitnow import ArbeitnowProvider

        def page(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=R.ARBEITNOW_PAGE_2 if "page=2" in str(request.url) else R.ARBEITNOW_PAGE_1)

        provider_http({"arbeitnow.com/api/job-board-api": page})
        res = await _fetch(ArbeitnowProvider(), "all")
        assert [j.external_id for j in res.jobs] == [
            "ml-engineer-testlab-berlin-101",
            "werkstudent-backend-testlab-102",
        ]
        assert res.complete  # walked to links.next == null
        assert normalize(res.jobs[1]).employment_type == EmploymentType.part_time
        assert normalize(res.jobs[1]).work_mode == WorkMode.remote

        settings_env(ARBEITNOW_MAX_PAGES=1)
        partial = await _fetch(ArbeitnowProvider(), "all")
        assert not partial.complete  # stopped early: absence can't mean expiry

    async def test_greenhouse_unescapes_html_and_leaves_posted_date_empty(self, provider_http):
        from app.integrations.jobs.greenhouse import GreenhouseProvider

        provider_http({"boards-api.greenhouse.io/v1/boards/testcorp/jobs": R.GREENHOUSE})
        res = await _fetch(GreenhouseProvider(), "testcorp")
        j = normalize(res.jobs[0])
        assert "&lt;" not in j.description and "Hybrid role" in j.description
        assert j.work_mode == WorkMode.hybrid and j.country == "India"
        assert j.posted_at is None  # not in the list response; not guessed
        assert j.skills["kubernetes"] == SkillImportance.required
        assert j.external_id == "testcorp:7001"

    async def test_lever_falls_back_to_eu_instance(self, provider_http):
        from app.integrations.jobs.lever import LeverProvider

        seen = provider_http({"api.eu.lever.co/v0/postings/testsite": R.LEVER})
        res = await _fetch(LeverProvider(), "testsite")
        assert any("api.lever.co" in u for u in seen) and any("api.eu.lever.co" in u for u in seen)
        j = normalize(res.jobs[0])
        assert j.work_mode == WorkMode.remote and j.salary_period == "year" and j.salary_currency == "INR"
        assert j.skills["react"] == SkillImportance.required and j.skills["next.js"] == SkillImportance.preferred

    async def test_adzuna_needs_keys_and_marks_snippets_and_estimates(self, provider_http, settings_env):
        from app.integrations.jobs.adzuna import AdzunaProvider

        assert AdzunaProvider().scopes() == []  # no keys → nothing to fetch
        settings_env(ADZUNA_APP_ID="id", ADZUNA_APP_KEY="key", ADZUNA_MAX_PAGES=1)
        seen = provider_http({"api.adzuna.com/v1/api/jobs/in/search/1": R.ADZUNA})
        res = await _fetch(AdzunaProvider(), "python developer|bangalore")
        assert not res.complete
        assert "where=bangalore" in seen[0] and "app_key=key" in seen[0]
        j = normalize(res.jobs[0])
        assert j.raw["description_is_snippet"] is True
        assert j.salary_is_estimated and j.salary_currency == "INR"
        assert j.country == "India"


class TestHttp:
    async def test_retries_429_then_succeeds(self, provider_http):
        calls = {"n": 0}

        def flaky(request):
            calls["n"] += 1
            return (
                httpx.Response(429, headers={"Retry-After": "1"})
                if calls["n"] == 1
                else httpx.Response(200, json={"ok": 1})
            )

        provider_http({"example.test": flaky})
        async with http_client() as c:
            assert await get_json(c, "https://example.test/x") == {"ok": 1}
        assert calls["n"] == 2

    async def test_errors_are_typed(self, provider_http):
        provider_http({"example.test/denied": lambda r: httpx.Response(403)})
        async with http_client() as c:
            with pytest.raises(ProviderError, match="not found"):
                await get_json(c, "https://example.test/missing")
            with pytest.raises(ProviderError, match="access denied"):
                await get_json(c, "https://example.test/denied")


class TestNormalize:
    def test_html_to_text_is_safe_plain_text(self):
        t = html_to_text("<p>Hi</p><script>alert(1)</script><ul><li>One</li><li>Two</li></ul>")
        assert "alert" not in t and "<" not in t
        assert t == "Hi\n• One\n• Two"

    @pytest.mark.parametrize(
        ("hint", "title", "loc", "text", "want"),
        [
            ("remote", "Engineer", None, "", WorkMode.remote),
            ("on-site", "Engineer", None, "", WorkMode.onsite),
            (None, "Engineer (Hybrid)", None, "", WorkMode.hybrid),
            (None, "Engineer", "Remote - India", "", WorkMode.remote),
            (None, "Engineer", "Pune", "You will work from office 5 days.", WorkMode.onsite),
            (None, "Engineer", "Pune", "Great team.", WorkMode.unknown),
        ],
    )
    def test_work_mode(self, hint, title, loc, text, want):
        assert classify_work_mode(hint, title, loc, text) == want

    def test_employment_and_experience(self):
        assert classify_employment(None, "Software Engineering Intern") == EmploymentType.internship
        assert classify_employment("Werkstudent", "Backend") == EmploymentType.part_time
        assert classify_experience("Senior Backend Engineer", "", EmploymentType.full_time)[0] == ExperienceLevel.senior
        lvl, lo, hi = classify_experience(
            "Backend Engineer", "We need 2-4 years of experience in Go.", EmploymentType.full_time
        )
        assert (lvl, lo, hi) == (ExperienceLevel.entry, 2.0, 4.0)
        assert (
            classify_experience("Backend Engineer", "Nothing stated", EmploymentType.full_time)[0]
            == ExperienceLevel.unknown
        )

    @pytest.mark.parametrize(
        ("text", "want"),
        [
            ("$40,000 - $50,000", (40000, 50000, "USD", "year")),
            ("₹9-14 LPA", (900000, 1400000, "INR", "year")),
            ("INR 30k-45k per month", (30000, 45000, "INR", "month")),
            ("€25 - €35 per hour", (25, 35, "EUR", "hour")),
            ("Competitive", (None, None, None, None)),
        ],
    )
    def test_salary(self, text, want):
        assert parse_salary_text(text) == want

    def test_skill_importance_by_section(self):
        t = (
            "About us\nWe use Kafka internally.\nRequirements\n• Python\n• SQL\nNice to have\n• Docker\n"
            "• Strong knowledge of Redis is a must"
        )
        s = extract_skills(t)
        assert s["python"] == s["sql"] == SkillImportance.required
        assert s["docker"] == SkillImportance.preferred
        assert s["kafka"] == SkillImportance.mentioned
        assert s["redis"] == SkillImportance.required  # explicit "must" beats the section

    def test_dedupe_hash_ignores_noise(self):
        a = dedupe_hash("Testlab GmbH", "Machine Learning Engineer (m/f/d)", "Berlin, Germany")
        b = dedupe_hash("Testlab", "Machine Learning Engineer", "Berlin")
        c = dedupe_hash("Testlab", "Machine Learning Engineer", "Munich")
        assert a == b != c


def test_greenhouse_company_name_drops_board_suffix():
    from app.integrations.jobs.greenhouse import _company_name

    assert _company_name({"jobs": [{"company_name": "Rubrik Job Board"}]}, "rubrik") == "Rubrik"
    assert _company_name({"jobs": [{"company_name": "Acme Careers"}]}, "acme") == "Acme"
    assert _company_name({"jobs": [{"company_name": "GitLab"}]}, "gitlab") == "GitLab"
    assert _company_name({"jobs": [{}]}, "big-co") == "Big Co"
