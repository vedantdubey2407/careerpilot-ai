"""End-to-end resume API tests against real Postgres, Redis and local object storage."""

from __future__ import annotations

import io

import pytest

from tests.conftest import register_and_login
from tests.fixtures.resume_factory import build_docx, build_pdf

pytestmark = pytest.mark.asyncio

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


async def _user(client, auth_headers, email):
    h = auth_headers(await register_and_login(client, email))
    await client.patch("/api/v1/profile/preferences", headers=h, json={"target_roles": ["Backend Developer"]})
    return h


async def _upload(client, h, data=None, name="asha.pdf", mime=PDF_MIME):
    return await client.post("/api/v1/resume/upload", headers=h, files={"file": (name, data or build_pdf(), mime)})


async def test_upload_parse_analyse_and_skills(client, auth_headers):
    h = await _user(client, auth_headers, "up@example.com")
    r = await _upload(client, h)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["processing"] == "inline"
    res = body["resume"]
    assert res["status"] == "parsed" and res["is_primary"] is True
    assert len(res["versions"]) == 1 and res["versions"][0]["overall_score"] is not None

    v = (await client.get(f"/api/v1/resume/{res['id']}/versions/{res['versions'][0]['id']}", headers=h)).json()
    assert v["parsed"]["resume"]["email"] == "asha.rao.dev@example.com"
    assert v["parsed"]["method"] == "rules"
    assert v["analysis"]["target_role"] == "Backend Developer"

    skills = (await client.get("/api/v1/profile/skills", headers=h)).json()
    by = {s["skill"]: s for s in skills}
    assert "FastAPI" in by and "PostgreSQL" in by
    assert any(e["section"] == "experience" for e in by["FastAPI"]["evidence"])
    assert by["FastAPI"]["level"] == "not_assessed"  # proficiency isn't guessed from a resume

    cand = (await client.get("/api/v1/profile/candidate", headers=h)).json()
    assert cand["full_name"] == "Asha Rao" and cand["education"][0]["graduation_year"] == 2026


async def test_docx_upload_works(client, auth_headers):
    h = await _user(client, auth_headers, "docx@example.com")
    r = await _upload(client, h, build_docx(), "asha.docx", DOCX_MIME)
    assert r.status_code == 201 and r.json()["resume"]["status"] == "parsed"


async def test_upload_rejections(client, auth_headers):
    h = await _user(client, auth_headers, "rej@example.com")
    r = await _upload(client, h, b"hello, I am a text file", "cv.pdf")
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported_type"
    pdf = build_pdf()
    assert (await _upload(client, h, pdf)).status_code == 201
    dup = await _upload(client, h, pdf, name="renamed.pdf")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "duplicate_resume"
    big = await _upload(client, h, b"%PDF-" + b"0" * (6 * 1024 * 1024))
    assert big.status_code == 413


async def test_resumes_are_private(client, auth_headers):
    ha = await _user(client, auth_headers, "owner@example.com")
    hb = await _user(client, auth_headers, "intruder@example.com")
    res = (await _upload(client, ha)).json()["resume"]
    rid, vid = res["id"], res["versions"][0]["id"]
    for method, url in [
        ("GET", f"/api/v1/resume/{rid}"),
        ("GET", f"/api/v1/resume/{rid}/report"),
        ("GET", f"/api/v1/resume/{rid}/versions/{vid}"),
        ("GET", f"/api/v1/resume/{rid}/versions/{vid}/export?format=pdf"),
        ("POST", f"/api/v1/resume/{rid}/reprocess"),
        ("POST", f"/api/v1/resume/{rid}/primary"),
        ("DELETE", f"/api/v1/resume/{rid}"),
    ]:
        r = await client.request(method, url, headers=hb)
        assert r.status_code == 404, (method, url, r.status_code)
    r = await client.post("/api/v1/resume/analyze", headers=hb, json={"resume_id": rid})
    assert r.status_code == 404
    assert (await client.get("/api/v1/resume", headers=hb)).json() == []
    assert (await client.get("/api/v1/profile/skills", headers=hb)).json() == []
    # Owner still has it.
    assert (await client.get(f"/api/v1/resume/{rid}", headers=ha)).status_code == 200


async def test_export_pdf_and_docx(client, auth_headers):
    h = await _user(client, auth_headers, "exp@example.com")
    res = (await _upload(client, h)).json()["resume"]
    base = f"/api/v1/resume/{res['id']}/versions/{res['versions'][0]['id']}/export"
    pdf = await client.get(f"{base}?format=pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"
    assert "attachment" in pdf.headers["content-disposition"]
    docx_r = await client.get(f"{base}?format=docx", headers=h)
    import docx

    text = "\n".join(p.text for p in docx.Document(io.BytesIO(docx_r.content)).paragraphs)
    assert "Asha Rao" in text and "Quillstack Labs" in text
    # Re-parsing our own export recovers the same core facts.
    from app.services.resume.files import extract_text
    from app.services.resume.heuristic_parser import parse

    again = parse(extract_text(pdf.content, "pdf").text).resume
    assert again.email == "asha.rao.dev@example.com"


async def test_reanalyse_for_another_role(client, auth_headers):
    h = await _user(client, auth_headers, "role@example.com")
    rid = (await _upload(client, h)).json()["resume"]["id"]
    r = await client.post("/api/v1/resume/analyze", headers=h, json={"resume_id": rid, "target_role": "AI/ML Engineer"})
    assert r.status_code == 200
    rep = r.json()["report"]
    assert rep["matched_role_profile"] == "ai/ml engineer"
    stored = (await client.get(f"/api/v1/resume/{rid}/report", headers=h)).json()["report"]
    assert stored["target_role"] == "AI/ML Engineer"


async def test_ai_endpoints_report_missing_llm_honestly(client, auth_headers):
    h = await _user(client, auth_headers, "nollm@example.com")
    rid = (await _upload(client, h)).json()["resume"]["id"]
    r = await client.post(
        "/api/v1/resume/improve",
        headers=h,
        json={"resume_id": rid, "kind": "bullet", "text": "Responsible for data cleaning"},
    )
    assert r.status_code == 503 and r.json()["error"]["code"] == "llm_not_configured"
    r = await client.post(
        "/api/v1/resume/optimize", headers=h, json={"resume_id": rid, "target_role": "Backend Developer"}
    )
    assert r.status_code == 503


async def test_improve_rejects_text_not_in_resume(client, auth_headers, mock_llm):
    mock_llm(lambda body: {"rewritten": "x y z", "what_changed": "x"})
    h = await _user(client, auth_headers, "foreign@example.com")
    rid = (await _upload(client, h)).json()["resume"]["id"]
    r = await client.post(
        "/api/v1/resume/improve",
        headers=h,
        json={"resume_id": rid, "kind": "bullet", "text": "Led a team of 50 engineers at Google"},
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "text_not_in_resume"


async def test_optimize_creates_guarded_tailored_version(client, auth_headers, mock_llm):
    def handler(body):
        sys = body["messages"][0]["content"]
        if "professional summary" in sys:
            return {
                "rewritten": "Computer science student building backend services with FastAPI and PostgreSQL.",
                "what_changed": "Focused on backend work.",
            }
        prompt = body["messages"][1]["content"]
        if "<<<ORIGINAL" not in prompt:  # the resume-parsing call: reply off-schema -> rules fallback
            return {"unexpected": True}
        original = prompt.split("<<<ORIGINAL", 1)[1].split("ORIGINAL>>>", 1)[0]
        if "data cleaning" in original:
            return {"rewritten": "Cleaned 12,000 images for the classifier", "what_changed": "Added scale."}
        return {"rewritten": "Wrote unit tests with Pytest for the backend services", "what_changed": "Action verb."}

    mock_llm(handler)
    h = await _user(client, auth_headers, "opt@example.com")
    rid = (await _upload(client, h)).json()["resume"]["id"]
    r = await client.post(
        "/api/v1/resume/optimize", headers=h, json={"resume_id": rid, "target_role": "Backend Developer"}
    )
    assert r.status_code == 201, r.text
    v = r.json()
    assert v["is_optimized"] and v["version_number"] == 2 and v["label"] == "Tailored for Backend Developer"
    changes = v["parsed"]["optimization"]["changes"]
    blocked = [c for c in changes if c["blocked"]]
    accepted = [c for c in changes if not c["blocked"]]
    assert any("Adds numbers" in " ".join(c["issues"]) for c in blocked)  # invented "12,000" refused
    assert any(c["improved"] == "Wrote unit tests with Pytest for the backend services" for c in accepted)
    bullets = [b for p in v["parsed"]["resume"]["projects"] for b in p["bullets"]]
    assert "Responsible for data cleaning" in bullets  # blocked rewrite left the original in place
    assert "Cleaned 12,000 images for the classifier" not in bullets
    assert v["analysis"]["overall_score"] >= 0
    # The original version is untouched.
    listing = (await client.get(f"/api/v1/resume/{rid}", headers=h)).json()
    assert [x["is_optimized"] for x in listing["versions"]] == [False, True]


async def test_candidate_corrections_persist_across_reprocessing(client, auth_headers):
    h = await _user(client, auth_headers, "fix@example.com")
    rid = (await _upload(client, h)).json()["resume"]["id"]
    r = await client.patch(
        "/api/v1/profile/candidate",
        headers=h,
        json={"location": "Mysuru, Karnataka", "skills": ["Python", "FastAPI", "Kotlin", "Kafka"]},
    )
    assert r.status_code == 200
    assert r.json()["user_corrected"] and r.json()["extraction_confidence"]["location"]["source"] == "user"
    skills = {s["skill"]: s["source"] for s in (await client.get("/api/v1/profile/skills", headers=h)).json()}
    assert set(skills) == {"Python", "FastAPI", "Kotlin", "Kafka"}

    assert (await client.post(f"/api/v1/resume/{rid}/reprocess", headers=h)).status_code == 200
    cand = (await client.get("/api/v1/profile/candidate", headers=h)).json()
    assert cand["location"] == "Mysuru, Karnataka"  # correction not overwritten
    after = {s["skill"]: s["source"] for s in (await client.get("/api/v1/profile/skills", headers=h)).json()}
    assert after["Kotlin"] == "user" and after["Kafka"] == "user"
    assert "PostgreSQL" in after  # resume-derived skills re-added alongside the user's


async def test_delete_resume_removes_file_and_resume_skills(client, auth_headers):
    from sqlalchemy import select

    from app.database.session import get_sessionmaker
    from app.integrations.storage import get_storage
    from app.models import Resume

    h = await _user(client, auth_headers, "del@example.com")
    rid = (await _upload(client, h)).json()["resume"]["id"]
    async with get_sessionmaker()() as db:
        key = (await db.execute(select(Resume.storage_key).where(Resume.id == rid))).scalar_one()
    assert await get_storage().exists(key)
    assert (await client.delete(f"/api/v1/resume/{rid}", headers=h)).status_code == 200
    assert not await get_storage().exists(key)
    assert (await client.get("/api/v1/profile/skills", headers=h)).json() == []
    assert (await client.get(f"/api/v1/resume/{rid}", headers=h)).status_code == 404


async def test_queue_mode_enqueues_instead_of_processing(client, auth_headers, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("TASK_MODE", "queue")
    get_settings.cache_clear()
    try:
        h = await _user(client, auth_headers, "queue@example.com")
        r = await _upload(client, h)
        assert r.status_code == 201
        assert r.json()["processing"] == "queued" and r.json()["resume"]["status"] == "uploaded"
        from app.core.redis import get_redis

        keys = await get_redis().keys("arq:job:*")
        assert any(k.startswith("arq:job:resume:") for k in keys)
        # The worker function processes it.
        from app.workers.settings import process_resume

        await process_resume({}, r.json()["resume"]["id"])
        got = (await client.get(f"/api/v1/resume/{r.json()['resume']['id']}", headers=h)).json()
        assert got["status"] == "parsed"
    finally:
        from app.core.tasks import close_task_pool

        await close_task_pool()
        get_settings.cache_clear()
