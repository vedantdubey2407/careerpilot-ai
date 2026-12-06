"""Mock interviews: grounded questions, rubric evaluation (faked model), persistence, history, isolation."""

from __future__ import annotations

import json
import re

from tests.conftest import register_and_login
from tests.test_career_intel import P, R, seed, user

LONG = (
    "When our team's API got slow I profiled the endpoints, found an N+1 query in the job tracker, and fixed it "
    "with a join and an index in PostgreSQL. I wrote a test to keep it from coming back, and the page loaded "
    "noticeably faster afterwards, which taught me to measure before changing things."
)


def _rubric(improved: str, clarity: int | None = 4, tech: int | None = 3) -> dict:
    c = lambda s, r="Clear reasoning about the query.": {"score": s, "reason": r}  # noqa: E731
    return {
        "technical_correctness": c(tech),
        "conceptual_understanding": c(tech),
        "clarity": c(clarity),
        "relevance": c(4),
        "depth": c(3),
        "communication": c(4),
        "strengths": ["Concrete example"],
        "improvements": ["Say how you measured the speed-up"],
        "feedback": "A solid, specific answer that would be stronger with your own measurement.",
        "improved_answer": improved,
    }


async def test_template_interview_without_ai(client, auth_headers, app):  # noqa: ARG001
    h = await user(client, auth_headers, "iv@example.com")
    r = await client.post("/api/v1/interviews/start", headers=h, json={"role": "backend developer"})
    assert r.status_code == 201, r.text
    s = r.json()
    qs = s["questions"]
    assert len(qs) == 6 and s["status"] == "active" and s["question_sources"] == ["template"]
    cats = [q["category"] for q in qs]
    assert "job_specific" not in cats  # no posting chosen
    proj = next(q for q in qs if q["category"] == "project")
    assert proj["about"] in {"Job tracker", "Chat app"} and proj["about"] in proj["question"]
    resume_q = next((q for q in qs if q["category"] == "resume"), None)
    assert resume_q is None or "Backend Intern at Acme Labs" in resume_q["question"]
    tech = [q for q in qs if q["category"] == "technical"]
    assert tech and all(q["about"] for q in tech)
    assert s["next_question_id"] == qs[0]["id"] and s["progress"] == {"answered": 0, "questions": 6}

    short = (
        await client.post(
            "/api/v1/interviews/answer",
            headers=h,
            json={"session_id": s["id"], "question_id": qs[0]["id"], "answer": "I like code."},
        )
    ).json()
    assert "Too short" in short["evaluation"]["feedback"] and short["evaluation"]["scores"] == {}
    full = (
        await client.post(
            "/api/v1/interviews/answer",
            headers=h,
            json={"session_id": s["id"], "question_id": qs[0]["id"], "answer": LONG},
        )
    ).json()
    ev = full["evaluation"]
    assert ev["method"] == "basic_checks" and ev["average"] is None and "no AI provider" in ev["feedback"]
    sess = full["session"]
    assert len(sess["questions"][0]["answers"]) == 2  # both attempts kept
    assert sess["next_question_id"] == qs[1]["id"]

    done = (await client.post("/api/v1/interviews/evaluate", headers=h, json={"session_id": s["id"]})).json()
    assert done["status"] == "completed" and done["result"]["answered"] == 1 and done["result"]["scored"] == 0
    late = await client.post(
        "/api/v1/interviews/answer", headers=h, json={"session_id": s["id"], "question_id": qs[1]["id"], "answer": LONG}
    )
    assert late.status_code == 400 and late.json()["error"]["code"] == "interview_finished"

    hist = (await client.get("/api/v1/interviews/history", headers=h)).json()
    assert [x["id"] for x in hist] == [s["id"]] and hist[0]["questions"][0]["answers"] == []

    other = await user(client, auth_headers, "iv-other@example.com", profile=False, prefs=False)
    assert (await client.get(f"/api/v1/interviews/{s['id']}", headers=other)).status_code == 404
    bad = await client.post(
        "/api/v1/interviews/answer",
        headers=other,
        json={"session_id": s["id"], "question_id": qs[1]["id"], "answer": LONG},
    )
    assert bad.status_code == 404
    none = await client.post("/api/v1/interviews/start", headers=other, json={})
    assert none.status_code == 400 and none.json()["error"]["code"] == "no_target"
    assert (await client.delete(f"/api/v1/interviews/{s['id']}", headers=h)).status_code == 200


async def test_job_interview_uses_the_posting(client, auth_headers, app):  # noqa: ARG001
    [jid] = await seed("Backend Engineer", 1, [("kafka", R, 1), ("graphql", P, 1)])
    h = await user(client, auth_headers, "ivjob@example.com")
    s = (await client.post("/api/v1/interviews/start", headers=h, json={"job_id": str(jid), "count": 8})).json()
    assert s["target"] == "Backend Engineer at Co 0" and s["job_id"] == str(jid)
    js = next(q for q in s["questions"] if q["category"] == "job_specific")
    assert "Co 0" in js["question"] and "Kafka" in js["question"]
    assert {q["about"] for q in s["questions"] if q["category"] == "technical"} <= {"kafka", "graphql"}


async def test_ai_questions_and_rubric_are_validated(client, auth_headers, app, mock_llm):  # noqa: ARG001
    h = await user(client, auth_headers, "ivai@example.com")
    # The fake resume text comes from the profile (no upload), so the resume names Job tracker and Chat app.

    def reply(body):
        sys = body["messages"][0]["content"]
        if "You write interview questions" in sys:
            asked = re.findall(r"^\d+\. (\w+)$", body["messages"][-1]["content"], re.M)
            out = []
            for cat in asked:
                if cat == "project":
                    out.append(
                        {
                            "category": "project",
                            "question": "Tell me about the Spaceship app you built?",
                            "about": "Spaceship app",
                        }
                    )  # not on the resume -> replaced
                elif cat == "technical":
                    out.append(
                        {
                            "category": "technical",
                            "about": "Docker",
                            "question": "How did you keep Docker images small in the Job tracker project?",
                        }
                    )
                else:
                    out.append({"category": cat, "question": f"A good {cat} question about working on a team?"})
            return {"questions": out}
        if "interview coach" in sys:
            answer = body["messages"][-1]["content"]
            if "first attempt" in answer:
                return _rubric("I fixed an N+1 query and cut load time by 40%.")  # invents a number
            return _rubric(
                "I profiled the API, found an N+1 query in the job tracker, and fixed it with a join "
                "and an index in PostgreSQL, then added a test so it wouldn't return."
            )
        raise AssertionError(sys[:80])

    calls = mock_llm(reply)
    s = (await client.post("/api/v1/interviews/start", headers=h, json={"role": "backend developer"})).json()
    proj = next(q for q in s["questions"] if q["category"] == "project")
    assert proj["source"] == "template" and "Spaceship" not in proj["question"]
    tech = next(q for q in s["questions"] if q["category"] == "technical")
    assert tech["source"] == "ai" and tech["about"] == "docker"
    assert any("isn't on the resume" in n for n in s["notes"])
    assert set(s["question_sources"]) == {"ai", "template"}

    beh = next(q for q in s["questions"] if q["category"] == "behavioral")
    e1 = (
        await client.post(
            "/api/v1/interviews/answer",
            headers=h,
            json={"session_id": s["id"], "question_id": tech["id"], "answer": LONG + " first attempt"},
        )
    ).json()["evaluation"]
    assert e1["method"] == "ai_rubric" and e1["scores"]["clarity"]["score"] == 4 and e1["average"] == 3.5
    assert e1["improved_answer"] is None and any("40" in x for x in e1["improved_answer_withheld"])
    e2 = (
        await client.post(
            "/api/v1/interviews/answer",
            headers=h,
            json={"session_id": s["id"], "question_id": beh["id"], "answer": LONG},
        )
    ).json()["evaluation"]
    assert e2["subjective"] and e2["scores"]["technical_correctness"]["score"] is None
    assert e2["scores"]["technical_correctness"]["reason"] == "Not applicable" and e2["average"] == 3.8
    assert e2["improved_answer"].startswith("I profiled the API")
    prompt = next(c for c in calls if "interview coach" in c["messages"][0]["content"])["messages"][-1]["content"]
    assert "<<<CANDIDATE ANSWER" in prompt

    r1 = (await client.post("/api/v1/interviews/evaluate", headers=h, json={"session_id": s["id"]})).json()["result"]
    assert r1["scored"] == 2 and r1["criteria"]["clarity"] == 4 and r1["criteria"]["technical_correctness"] == 3
    assert "compared_with" not in r1

    # A second session for the same target shows the change per criterion.
    s2 = (await client.post("/api/v1/interviews/start", headers=h, json={"role": "backend developer"})).json()
    q2 = next(q for q in s2["questions"] if q["category"] == "technical")
    await client.post(
        "/api/v1/interviews/answer", headers=h, json={"session_id": s2["id"], "question_id": q2["id"], "answer": LONG}
    )
    r2 = (await client.post("/api/v1/interviews/evaluate", headers=h, json={"session_id": s2["id"]})).json()["result"]
    assert r2["compared_with"]["session_id"] == s["id"] and r2["compared_with"]["change"]["clarity"] == 0.0


async def test_incomplete_rubric_falls_back(client, auth_headers, app, mock_llm):  # noqa: ARG001
    h = await user(client, auth_headers, "ivbad@example.com")
    mock_llm(
        lambda body: (
            {"questions": []}
            if "You write interview questions" in body["messages"][0]["content"]
            else _rubric("x", clarity=None)
        )
    )
    s = (
        await client.post("/api/v1/interviews/start", headers=h, json={"role": "backend developer", "count": 2})
    ).json()
    assert len(s["questions"]) == 2 and s["question_sources"] == ["template"]
    ev = (
        await client.post(
            "/api/v1/interviews/answer",
            headers=h,
            json={"session_id": s["id"], "question_id": s["questions"][0]["id"], "answer": LONG},
        )
    ).json()
    assert ev["evaluation"]["method"] == "basic_checks" and "incomplete" in ev["evaluation"]["feedback"]
    _ = json, register_and_login
