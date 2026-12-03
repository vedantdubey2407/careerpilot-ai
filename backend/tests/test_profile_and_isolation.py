from __future__ import annotations

import pytest

from tests.conftest import register_and_login

pytestmark = pytest.mark.asyncio


async def test_profile_defaults_and_update(client, auth_headers):
    h = auth_headers(await register_and_login(client, "p@example.com"))
    r = await client.get("/api/v1/profile", headers=h)
    assert r.status_code == 200
    assert r.json()["profile"]["onboarding_completed"] is False

    r = await client.patch(
        "/api/v1/profile",
        headers=h,
        json={"full_name": "Pat", "career_goal": "Backend engineer", "onboarding_completed": True},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["full_name"] == "Pat"
    assert body["profile"]["career_goal"] == "Backend engineer"
    assert body["profile"]["onboarding_completed"] is True


async def test_preferences_validation(client, auth_headers):
    h = auth_headers(await register_and_login(client, "pref@example.com"))
    r = await client.patch(
        "/api/v1/profile/preferences",
        headers=h,
        json={
            "target_roles": ["Backend Developer"],
            "work_modes": ["remote", "hybrid"],
            "preferred_locations": ["Bengaluru"],
        },
    )
    assert r.status_code == 200
    assert r.json()["profile"]["work_modes"] == ["remote", "hybrid"]
    r = await client.patch("/api/v1/profile/preferences", headers=h, json={"work_modes": ["moon"]})
    assert r.status_code == 422


async def test_users_cannot_see_each_others_profile(client, auth_headers):
    ha = auth_headers(await register_and_login(client, "alice@example.com"))
    hb = auth_headers(await register_and_login(client, "bob@example.com"))
    await client.patch("/api/v1/profile", headers=ha, json={"career_goal": "ALICE-SECRET-GOAL"})
    r = await client.get("/api/v1/profile", headers=hb)
    assert r.json()["user"]["email"] == "bob@example.com"
    assert "ALICE-SECRET-GOAL" not in r.text


async def test_skills_empty_before_resume(client, auth_headers):
    h = auth_headers(await register_and_login(client, "s@example.com"))
    r = await client.get("/api/v1/profile/skills", headers=h)
    assert r.status_code == 200 and r.json() == []
