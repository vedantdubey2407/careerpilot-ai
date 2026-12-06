"""Analytics from real records, AI usage logging (metadata only), operator access."""

from __future__ import annotations

import httpx
from sqlalchemy import select

from app.database.session import get_sessionmaker
from app.models import LLMCall, RecommendationRun
from tests.test_career_intel import user
from tests.test_recommendations_api import demo  # noqa: F401 - fixture


async def test_empty_user_gets_empty_states(client, auth_headers, app):  # noqa: ARG001
    h = await user(client, auth_headers, "an0@example.com", profile=False, prefs=False)
    a = (await client.get("/api/v1/analytics", headers=h)).json()
    assert a["funnel"]["tracked"] == 0 and a["funnel"]["applied"] == 0
    assert a["conversion"]["applied_to_interview"] == {"num": 0, "den": 0, "rate": None}
    assert a["skills"]["available"] is False and "target role" in a["skills"]["reason"]
    assert len(a["applications_over_time"]) == 12 and a["recommendation_trend"] == []
    assert a["learning"]["milestones"] == 0 and a["interviews"]["sessions"] == 0


async def test_funnel_conversion_and_trends(client, auth_headers, demo):  # noqa: F811
    h = await user(client, auth_headers, "an1@example.com")
    await client.post("/api/v1/recommendations/generate", headers=h)
    await client.post("/api/v1/recommendations/generate", headers=h)

    async def track(company, path):
        a = (await client.post("/api/v1/applications", headers=h, json={"company": company, "role": "Dev"})).json()
        for st in path:
            await client.patch(f"/api/v1/applications/{a['id']}", headers=h, json={"status": st})

    await track("A", ["applied", "interview", "offer"])
    await track("B", ["applied", "rejected"])
    await track("C", [])
    a = (await client.get("/api/v1/analytics", headers=h)).json()
    f = a["funnel"]
    assert f["tracked"] == 3 and f["applied"] == 2 and f["interviews"] == 1 and f["offers"] == 1
    assert f["discovered"] > 0 and f["matched"] > 0
    assert a["conversion"]["applied_to_interview"] == {"num": 1, "den": 2, "rate": 0.5}
    assert a["conversion"]["interview_to_offer"]["rate"] == 1.0
    dist = {x["status"]: x["count"] for x in a["status_distribution"]}
    assert dist["offer"] == 1 and dist["rejected"] == 1 and dist["saved"] == 1
    assert a["applications_over_time"][-1]["added"] == 3 and a["applications_over_time"][-1]["applied"] == 2
    assert sum(w["application_updates"] for w in a["activity"]) == 3 + 5  # 3 creations + 5 status changes
    assert len(a["recommendation_trend"]) == 2 and a["recommendation_trend"][0]["kept"] > 0
    assert any(r["role"] == "backend developer" for r in a["top_roles"])
    assert sum(c["count"] for c in a["job_categories"]) == f["matched"]
    sk = a["skills"]
    assert sk["available"] and sk["role"] == "backend developer" and sk["demand"]
    assert any(d["on_profile"] for d in sk["demand"])
    async with get_sessionmaker()() as db:
        runs = (await db.execute(select(RecommendationRun))).scalars().all()
    assert len(runs) == 2 and runs[0].scoring_version == "match-v2"


async def test_ai_calls_are_logged_without_content(client, auth_headers, app, mock_llm, settings_env):  # noqa: ARG001
    h = await user(client, auth_headers, "an2@example.com")
    mock_llm(lambda body: {"title": "Summary", "content": "Backend developer building Python APIs with FastAPI."})
    assert (
        await client.post("/api/v1/documents/generate", headers=h, json={"kind": "professional_summary"})
    ).status_code == 201
    mock_llm(lambda body: httpx.Response(429, json={"error": "rate"}))
    r = await client.post("/api/v1/documents/generate", headers=h, json={"kind": "professional_summary"})
    assert r.status_code == 503

    u = (await client.get("/api/v1/analytics/ai-usage", headers=h)).json()
    docs = next(f for f in u["features"] if f["feature"] == "documents")
    # 1 success; the 429 is tried on the primary and the fallback model.
    assert docs["calls"] == 3 and docs["failed"] == 2 and docs["errors"] == {"rate_limit": 2}
    assert docs["input_tokens"] == 100 and docs["output_tokens"] == 50 and docs["p50_ms"] is not None
    assert u["totals"]["cost_usd"] is None and u["totals"]["cost_configured"] is False
    async with get_sessionmaker()() as db:
        row = (await db.execute(select(LLMCall).where(LLMCall.ok.is_(True)))).scalars().first()
    assert row.user_id is not None and row.feature == "documents"
    assert not any(hasattr(row, k) for k in ("prompt", "content", "completion"))

    settings_env(LLM_COST_INPUT_PER_MTOK="1.0", LLM_COST_OUTPUT_PER_MTOK="2.0")
    u = (await client.get("/api/v1/analytics/ai-usage", headers=h)).json()
    assert u["totals"]["cost_usd"] == round(100 / 1e6 + 50 * 2 / 1e6, 4) and u["totals"]["cost_configured"]

    other = await user(client, auth_headers, "an3@example.com", profile=False, prefs=False)
    assert (await client.get("/api/v1/analytics/ai-usage", headers=other)).json()["totals"]["calls"] == 0
    assert (await client.get("/api/v1/analytics/ai-usage/all", headers=other)).status_code == 403
    settings_env(ADMIN_EMAILS="an3@example.com")
    allu = (await client.get("/api/v1/analytics/ai-usage/all", headers=other)).json()
    assert allu["scope"] == "all users" and allu["totals"]["calls"] == 3


def test_cli_usage_report_formats():
    from app.cli import format_usage

    out = format_usage(
        {
            "days": 7,
            "scope": "all users",
            "totals": {"calls": 2, "failed": 1, "input_tokens": 10, "output_tokens": 5, "cost_usd": None},
            "features": [
                {
                    "feature": "documents",
                    "calls": 2,
                    "failed": 1,
                    "p50_ms": 12,
                    "p95_ms": 30,
                    "input_tokens": 10,
                    "output_tokens": 5,
                    "errors": {"timeout": 1},
                }
            ],
            "assistant": {"runs": 0, "runs_with_failures": 0, "tool_calls": 0, "tools": []},
        }
    )
    assert "documents" in out and "timeout=1" in out and "not configured" in out
