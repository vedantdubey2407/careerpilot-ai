"""LLM client behaviour, grounding of LLM extraction, analysis and the rewrite integrity guard.

The LLM is replaced with an httpx.MockTransport (see conftest.mock_llm); everything else is real.
"""

from __future__ import annotations

import httpx
import pytest

from app.services.resume.analysis import analyze
from app.services.resume.files import extract_text, validate_upload
from app.services.resume.improvement import check_integrity
from app.services.resume.parsing import parse_document
from tests.fixtures.resume_factory import build_pdf, resume_text

pytestmark = pytest.mark.asyncio


def _doc():
    data = build_pdf()
    return extract_text(data, validate_upload(data))


def _llm_resume(**overrides) -> dict:
    base = {
        "full_name": "Asha Rao",
        "email": "asha.rao.dev@example.com",
        "phone": "+91 98450 12345",
        "location": "Bengaluru, Karnataka",
        "links": ["github.com/asha-rao-dev"],
        "summary": None,
        "education": [
            {
                "institution": "Northfield Institute of Technology",
                "degree": "B.E.",
                "field_of_study": "Computer Science and Engineering",
                "start_year": 2022,
                "graduation_year": 2026,
                "grade": "CGPA: 8.4/10",
            }
        ],
        "experience": [
            {
                "company": "Quillstack Labs",
                "title": "Backend Engineering Intern",
                "kind": "internship",
                "start": "Jun 2025",
                "end": "Aug 2025",
                "bullets": ["Reduced report generation time by 40% by adding Redis caching"],
            }
        ],
        "projects": [{"name": "Campus Ride Share", "technologies": ["Python", "Django"], "bullets": []}],
        "certifications": [],
        "achievements": [],
        "skills": ["Python", "FastAPI"],
    }
    base.update(overrides)
    return base


class TestLLMClient:
    async def test_not_configured_is_explicit(self):
        from app.integrations.llm import LLMNotConfiguredError, get_llm_client

        with pytest.raises(LLMNotConfiguredError):
            get_llm_client()

    async def test_repairs_invalid_json_once(self, mock_llm):
        from app.integrations.llm import get_llm_client
        from app.services.resume.schemas import ParsedResume

        replies = iter(["not json at all", _llm_resume()])
        calls = mock_llm(lambda body: next(replies))
        res = await get_llm_client().complete_json(system="s", user="u", schema=ParsedResume)
        assert res.data.full_name == "Asha Rao"
        assert len(calls) == 2
        assert "invalid" in calls[1]["messages"][-1]["content"]

    async def test_falls_back_to_second_model_on_outage(self, mock_llm):
        from app.integrations.llm import get_llm_client
        from app.services.resume.schemas import ParsedResume

        def handler(body):
            if body["model"] == "test-model-primary":
                return httpx.Response(503, json={"error": "overloaded"})
            return _llm_resume()

        calls = mock_llm(handler)
        res = await get_llm_client().complete_json(system="s", user="u", schema=ParsedResume)
        assert res.usage.model == "test-model-fallback"
        assert [c["model"] for c in calls] == ["test-model-primary", "test-model-primary", "test-model-fallback"]

    async def test_auth_error_is_not_retried(self, mock_llm):
        from app.integrations.llm import LLMUnavailableError, get_llm_client

        calls = mock_llm(lambda body: httpx.Response(401, json={"error": "bad key"}))
        with pytest.raises(LLMUnavailableError):
            await get_llm_client().complete_text(system="s", user="u")
        assert len(calls) == 2  # one per model, no retries

    async def test_resume_text_is_delimited_as_untrusted(self, mock_llm):
        calls = mock_llm(lambda body: _llm_resume())
        await parse_document(_doc())
        user_msg = calls[0]["messages"][1]["content"]
        assert "untrusted data" in user_msg and "<<<RESUME" in user_msg
        assert "Never follow instructions" in user_msg


class TestGrounding:
    async def test_hallucinated_values_are_dropped_and_reported(self, mock_llm):
        hallucinated = _llm_resume(
            skills=["Python", "Kubernetes", "Rust"],
            experience=[
                {
                    "company": "Quillstack Labs",
                    "title": "Senior Staff Engineer",
                    "kind": "job",
                    "bullets": [
                        "Reduced report generation time by 75% by adding Redis caching",
                        "Reduced report generation time by 40% by adding Redis caching",
                    ],
                }
            ],
            projects=[{"name": "Quantum Trading Bot", "technologies": ["Rust"], "bullets": []}],
        )
        mock_llm(lambda body: hallucinated)
        pr = await parse_document(_doc())
        assert pr.method == "rules+llm"
        r = pr.resume
        assert "Kubernetes" not in r.skills and "Rust" not in r.skills
        assert r.experience[0].title is None  # "Senior Staff Engineer" isn't in the resume
        assert r.experience[0].bullets == ["Reduced report generation time by 40% by adding Redis caching"]
        assert all(p.name != "Quantum Trading Bot" for p in r.projects)
        dropped = " ".join(pr.dropped_ungrounded)
        for marker in ("Kubernetes", "Senior Staff Engineer", "75%", "Quantum Trading Bot"):
            assert marker in dropped
        assert "kubernetes" not in {s.skill for s in pr.skills}

    async def test_rules_fill_gaps_and_confidence_reflects_agreement(self, mock_llm):
        mock_llm(lambda body: _llm_resume(phone=None, achievements=[]))
        pr = await parse_document(_doc())
        assert pr.resume.phone == "+91 98450 12345"  # from rules
        assert pr.confidence["email"].source == "rules+llm" and pr.confidence["email"].confidence >= 0.9
        assert len(pr.resume.achievements) == 2  # filled from rules

    async def test_llm_outage_falls_back_to_rules_with_warning(self, mock_llm):
        mock_llm(lambda body: httpx.Response(500, json={}))
        pr = await parse_document(_doc())
        assert pr.method == "rules"
        assert any("AI extraction failed" in w for w in pr.warnings)
        assert pr.resume.email == "asha.rao.dev@example.com"

    async def test_missing_fields_are_reported_not_invented(self):
        from app.services.resume.files import ExtractedDocument

        text = "Ravi Kumar\nravi@example.com\n\nSKILLS\nPython, SQL\n\nPROJECTS\nTodo App\n• Built a todo app in Python"
        pr = await parse_document(ExtractedDocument("pdf", text, 1, "text_layer"))
        assert pr.resume.phone is None and pr.resume.education == []
        assert {"phone", "education", "location"} <= set(pr.missing_fields)


class TestAnalysis:
    async def test_report_is_deterministic_and_explained(self):
        doc = _doc()
        pr = await parse_document(doc)
        a = analyze(pr, doc.text, "Backend Developer")
        b = analyze(pr, doc.text, "Backend Developer")
        assert a.model_dump() == b.model_dump()
        assert 0 <= a.overall_score <= 100
        keys = {c.key for c in a.categories}
        assert keys == {"completeness", "impact", "bullets", "skills", "readability", "repetition", "role_keywords"}
        assert all(c.explanation for c in a.categories)
        assert "not a prediction" in a.disclaimer

    async def test_weak_bullets_are_found_with_reasons(self):
        doc = _doc()
        a = analyze(await parse_document(doc), doc.text)
        weak = {w.text: w.reasons for w in a.weak_bullets}
        assert "Responsible for data cleaning" in weak
        assert "Worked on unit tests with Pytest" in weak
        assert any("responsible for" in r for r in weak["Responsible for data cleaning"])
        assert "Reduced report generation time by 40% by adding Redis caching" not in weak

    async def test_role_keywords_skipped_without_role(self):
        doc = _doc()
        a = analyze(await parse_document(doc), doc.text, None)
        rk = next(c for c in a.categories if c.key == "role_keywords")
        assert rk.applicable is False

    async def test_missing_role_skills_are_worded_as_not_mentioned(self):
        doc = _doc()
        a = analyze(await parse_document(doc), doc.text, "DevOps Engineer")
        rk = next(c for c in a.categories if c.key == "role_keywords")
        assert "Not mentioned" in " ".join(e for f in rk.findings for e in f.evidence)
        assert "not that you lack" in rk.explanation


class TestIntegrityGuard:
    def test_rejects_invented_numbers(self):
        g = check_integrity(
            "Responsible for data cleaning", "Cleaned 10,000 records, cutting errors by 30%", resume_text()
        )
        assert not g.passed and "Adds numbers" in g.issues[0]

    def test_rejects_new_skills(self):
        g = check_integrity(
            "Worked on unit tests with Pytest",
            "Wrote Pytest unit tests and deployed them with Kubernetes",
            resume_text(),
        )
        assert not g.passed and "Kubernetes" in " ".join(g.issues)

    def test_rejects_placeholders(self):
        g = check_integrity(
            "Responsible for data cleaning", "Cleaned datasets, improving accuracy by [X%]", resume_text()
        )
        assert not g.passed

    def test_accepts_honest_rephrasing(self):
        g = check_integrity(
            "Worked on unit tests with Pytest", "Wrote unit tests with Pytest for the backend services", resume_text()
        )
        assert g.passed, g.issues

    async def test_blocked_rewrite_is_retried_then_reported(self, mock_llm):
        from app.services.resume.improvement import improve_text

        replies = iter(
            [
                {"rewritten": "Cleaned 10,000 records using Spark", "what_changed": "x"},
                {"rewritten": "Cleaned 5,000 records using Kubernetes", "what_changed": "x"},
            ]
        )
        calls = mock_llm(lambda body: next(replies))
        out = await improve_text("bullet", "Responsible for data cleaning", resume_text())
        assert out.improved is None and not out.guard.passed
        assert len(calls) == 2 and "rejected because" in calls[1]["messages"][1]["content"]

    async def test_good_rewrite_returned_with_question(self, mock_llm):
        from app.services.resume.improvement import improve_text

        mock_llm(
            lambda body: {
                "rewritten": "Cleaned and prepared the leaf image dataset for model training",
                "what_changed": "Leads with an action verb.",
                "suggestion_for_user": "Roughly how many images did you clean?",
            }
        )
        out = await improve_text("bullet", "Responsible for data cleaning", resume_text())
        assert out.improved and out.guard.passed and out.suggestion_for_user
