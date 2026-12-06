"""Career documents: grounded generation with fact checks (faked model), edit, export, isolation."""

from __future__ import annotations

from tests.test_career_intel import P, R, seed, user

GOOD = (
    "Dear Hiring Manager,\n\nI'm applying for the Backend Engineer role at Co 0. In my Backend Intern role at "
    "Acme Labs I built REST APIs with FastAPI and PostgreSQL, and my Job tracker project uses Python, FastAPI "
    "and Docker. I'm keen to work with Kafka, which this role asks for.\n\nBest regards"
)


async def test_requires_ai_and_resume(client, auth_headers, app):  # noqa: ARG001
    h = await user(client, auth_headers, "docs0@example.com")
    r = await client.post("/api/v1/documents/generate", headers=h, json={"kind": "professional_summary"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "llm_not_configured"
    empty = await user(client, auth_headers, "docs00@example.com", profile=False)
    r = await client.post("/api/v1/documents/generate", headers=empty, json={"kind": "professional_summary"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "no_profile"
    r = await client.post("/api/v1/documents/generate", headers=h, json={"kind": "resume"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "use_resume_module"


async def test_cover_letter_is_checked_and_rewritten(client, auth_headers, app, mock_llm):  # noqa: ARG001
    [jid] = await seed("Backend Engineer", 1, [("python", R, 1), ("kafka", P, 1)])
    h = await user(client, auth_headers, "docs1@example.com")
    replies = iter(
        [
            {
                "title": "Cover letter",
                "content": GOOD.replace("REST APIs", "REST APIs serving 40% more users with Kubernetes"),
            },
            {"title": "Cover letter for Co 0", "content": GOOD},
        ]
    )
    calls = mock_llm(lambda body: next(replies))
    r = await client.post(
        "/api/v1/documents/generate", headers=h, json={"kind": "cover_letter", "job_id": str(jid), "tone": "warm"}
    )
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["title"] == "Cover letter for Co 0" and d["content"] == GOOD and not d["needs_review"]
    assert d["checks"]["passed"] and "Kafka" in d["checks"]["warnings"][0]
    assert d["target"] == {"company": "Co 0", "role": "Backend Engineer"} and d["job_id"] == str(jid)
    fix = calls[1]["messages"][-1]["content"]
    assert "Numbers that aren't in your resume" in fix and "Kubernetes" in fix
    assert "<<<JOB POSTING" in calls[0]["messages"][-1]["content"]

    # Edit: the user owns the text now.
    e = (await client.patch(f"/api/v1/documents/{d['id']}", headers=h, json={"content": GOOD + "\nAsha"})).json()
    assert e["user_edited"] and e["content"].endswith("Asha")
    assert (await client.patch(f"/api/v1/documents/{d['id']}", headers=h, json={"content": " "})).status_code == 400

    pdf = await client.get(f"/api/v1/documents/{d['id']}/export", headers=h, params={"format": "pdf"})
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF" and "attachment" in pdf.headers["content-disposition"]
    docx = await client.get(f"/api/v1/documents/{d['id']}/export", headers=h, params={"format": "docx"})
    assert docx.status_code == 200 and docx.content[:2] == b"PK"

    other = await user(client, auth_headers, "docs-other@example.com", profile=False, prefs=False)
    assert (await client.get(f"/api/v1/documents/{d['id']}", headers=other)).status_code == 404
    assert (await client.get(f"/api/v1/documents/{d['id']}/export", headers=other)).status_code == 404
    assert (await client.get("/api/v1/documents", headers=other)).json() == []
    assert len((await client.get("/api/v1/documents", headers=h)).json()) == 1


async def test_failing_draft_is_marked_for_review(client, auth_headers, app, mock_llm):  # noqa: ARG001
    h = await user(client, auth_headers, "docs2@example.com")
    bad = {"title": "Summary", "content": "Backend developer at [Company] with Terraform skills, certified in AWS."}
    mock_llm(lambda body: bad)
    d = (await client.post("/api/v1/documents/generate", headers=h, json={"kind": "professional_summary"})).json()
    assert d["needs_review"] and not d["checks"]["passed"]
    errs = " ".join(d["checks"]["errors"])
    assert "placeholders" in errs and "Terraform" in errs and "promise or claim" in errs
    e = (
        await client.patch(
            f"/api/v1/documents/{d['id']}", headers=h, json={"content": "Backend developer building Python APIs."}
        )
    ).json()
    assert not e["needs_review"]


async def test_followup_and_project_need_their_subject(client, auth_headers, app, mock_llm):  # noqa: ARG001
    h = await user(client, auth_headers, "docs3@example.com")
    mock_llm(
        lambda body: {
            "title": "Follow-up",
            "content": "Hi Priya, I wanted to follow up on my application for "
            "the Platform Intern role at Example Labs. Thank you.",
        }
    )
    r = await client.post("/api/v1/documents/generate", headers=h, json={"kind": "followup"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "needs_application"
    a = (
        await client.post(
            "/api/v1/applications",
            headers=h,
            json={"company": "Example Labs", "role": "Platform Intern", "status": "applied", "recruiter_name": "Priya"},
        )
    ).json()
    d = (
        await client.post("/api/v1/documents/generate", headers=h, json={"kind": "followup", "application_id": a["id"]})
    ).json()
    assert d["checks"]["passed"] and d["application_id"] == a["id"]

    r = await client.post(
        "/api/v1/documents/generate", headers=h, json={"kind": "project_description", "project": "Nope"}
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "needs_project"
    ok = await client.post(
        "/api/v1/documents/generate", headers=h, json={"kind": "project_description", "project": "job tracker"}
    )
    assert ok.status_code == 201 and ok.json()["project"] == "Job tracker"
    kinds = (await client.get("/api/v1/documents/kinds", headers=h)).json()
    assert {k["kind"] for k in kinds} >= {"cover_letter", "followup", "linkedin_summary"}


def test_document_requests_route_to_the_application_agent():
    from app.agents.orchestrator import keyword_route

    assert keyword_route("Write a cover letter for the Stripe job") == ["application"]
    assert keyword_route("Draft a follow-up email for my Acme application") == ["application"]
    assert keyword_route("What are applications like these days?") == ["career_coach"]
