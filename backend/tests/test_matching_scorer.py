"""Unit tests for experience parsing and the deterministic match scorer (no database)."""

from __future__ import annotations

from datetime import date

import pytest

from app.models.enums import EmploymentType, ExperienceLevel, SkillImportance, SkillLevel, WorkMode
from app.services.matching.experience import parse_month, summarize_experience
from app.services.matching.scorer import (
    CandidateFeatures,
    CandidateSkillIn,
    FeedbackSignal,
    JobFeatures,
    JobSkillIn,
    Weights,
    match,
    role_fit,
    score_experience,
    score_location,
    score_preference,
    score_skills,
)

TODAY = date(2026, 12, 4)
REQ, PREF, MEN = SkillImportance.required, SkillImportance.preferred, SkillImportance.mentioned


# ------------------------------------------------------------------ experience
@pytest.mark.parametrize(
    ("value", "end", "expected"),
    [
        ("Jun 2025", False, 2025 * 12 + 5),
        ("June, 2025", False, 2025 * 12 + 5),
        ("Sept 2024", False, 2024 * 12 + 8),
        ("06/2025", False, 2025 * 12 + 5),
        ("2025-06", False, 2025 * 12 + 5),
        ("Jan '24", False, 2024 * 12),
        ("2023", False, 2023 * 12),
        ("2023", True, 2023 * 12 + 11),
        ("2026", True, 2026 * 12 + 11),  # capped at... December is after today, see next
        ("Present", True, 2026 * 12 + 11),
        ("Present", False, None),
        ("Summer 2024", False, None),
        ("13/2024", False, None),
        (None, False, None),
    ],
)
def test_parse_month(value, end, expected):
    got = parse_month(value, TODAY, is_end=end)
    if value == "2026" and end:
        expected = 2026 * 12 + 11  # today is Dec 2026, so the cap equals December
    assert got == expected


def test_summarize_merges_overlaps_and_separates_internships():
    s = summarize_experience(
        [
            {"title": "Software Engineer", "kind": "job", "start": "Jan 2024", "end": "Dec 2024"},  # 12
            {"title": "Freelance Dev", "kind": "job", "start": "Jun 2024", "end": "Mar 2025"},  # +3 (overlap)
            {"title": "ML Intern", "kind": "internship", "start": "Jun 2023", "end": "Aug 2023"},  # 3
            {"title": "Research Intern", "kind": "internship", "start": "Nov 2024", "end": "Feb 2025"},  # inside job
            {"title": "Volunteer", "kind": "other", "start": "2022", "end": "2023"},
            {"title": "Tutor", "kind": "job", "start": "sometime", "end": "later"},
        ],
        TODAY,
    )
    assert s.job_months == 15
    assert s.internship_months == 3  # the overlapping internship isn't double counted
    assert s.total_months == 18
    assert s.effective_years == round((15 + 1.5) / 12, 2)
    assert s.undated_roles == 1
    assert any("Volunteer" in n for n in s.notes)


def test_summarize_present_and_single_date():
    s = summarize_experience(
        [
            {"title": "Backend Intern", "kind": "internship", "start": "Oct 2026", "end": "Present"},
            {"title": "Hackathon", "kind": "job", "start": "Mar 2025"},
        ],
        TODAY,
    )
    assert s.internship_months == 3 and s.job_months == 1


# ------------------------------------------------------------------ helpers
def cand(**kw) -> CandidateFeatures:
    base = dict(
        skills={
            "python": CandidateSkillIn("python", "Python", demonstrated=True),
            "fastapi": CandidateSkillIn("fastapi", "FastAPI", demonstrated=True),
            "docker": CandidateSkillIn("docker", "Docker"),
            "postgresql": CandidateSkillIn("postgresql", "PostgreSQL", level=SkillLevel.needs_improvement),
        },
        effective_years=0.25,
        internship_months=6,
        project_count=3,
        is_student=True,
        location="Bengaluru",
        country="India",
        preferred_locations=["Bengaluru"],
        work_modes=["onsite", "hybrid", "remote"],
        employment_types=["internship", "full_time"],
        target_roles=["Backend Engineer"],
    )
    base.update(kw)
    return CandidateFeatures(**base)


def job(**kw) -> JobFeatures:
    base = dict(
        title="Backend Engineer Intern",
        company="Acme",
        location="Bengaluru, India",
        country="India",
        work_mode=WorkMode.onsite,
        employment_type=EmploymentType.internship,
        experience_level=ExperienceLevel.internship,
        min_years=None,
        max_years=None,
        skills=[
            JobSkillIn("python", "Python", REQ),
            JobSkillIn("postgresql", "PostgreSQL", REQ),
            JobSkillIn("kubernetes", "Kubernetes", REQ),
            JobSkillIn("docker", "Docker", PREF),
            JobSkillIn("redis", "Redis", PREF),
            JobSkillIn("git", "Git", MEN),
        ],
    )
    base.update(kw)
    return JobFeatures(**base)


# ------------------------------------------------------------------ skills
def test_skills_weights_importance_and_evidence():
    comp, matched, miss_req, miss_pref = score_skills(cand(), job())
    # required: python 1.0*1.0, postgresql 1.0*0.5, kubernetes 0; preferred: docker 0.5*0.75, redis 0;
    # mentioned: git 0.2*0  → earned 1.875 of 4.2
    assert comp.score == pytest.approx(100 * 1.875 / 4.2)
    assert matched == ["Python", "PostgreSQL", "Docker"]
    assert miss_req == ["Kubernetes"] and miss_pref == ["Redis"]
    assert comp.details["required_matched"] == 2 and comp.details["required_total"] == 3
    assert any("Kubernetes" in c for c in comp.concerns)


def test_posting_without_skills_is_weak_evidence_for_a_technical_profile():
    comp, *_ = score_skills(cand(), job(skills=[]))
    assert comp.score == 30 and comp.concerns  # not redistributed: that inflated non-technical roles
    few = cand(skills={"python": CandidateSkillIn("python", "Python")})
    comp, *_ = score_skills(few, job(skills=[]))
    assert comp.score is None  # too little on the profile to judge


def test_job_abroad_is_capped():
    berlin = job(location="Berlin, Germany", country=None)
    r = match(cand(), berlin, similarity=0.6, weights=Weights())
    assert r.weighted_score > 45 and r.score == 45
    assert r.caps[0]["rule"] == "outside_your_country" and r.caps[0]["applied"]
    assert r.concerns[0].startswith("Score capped at 45")
    # Listing the city as a preference lifts the cap
    r2 = match(cand(preferred_locations=["Bengaluru", "Berlin"]), berlin, similarity=0.6, weights=Weights())
    assert r2.caps == [] and r2.score > 45
    # Remote restricted to another region is capped too; open remote isn't
    us = match(cand(), job(work_mode=WorkMode.remote, location="USA only"), similarity=0.6, weights=Weights())
    assert us.score <= 45
    ww = match(cand(), job(work_mode=WorkMode.remote, location="Worldwide"), similarity=0.6, weights=Weights())
    assert ww.caps == []
    # Same-country jobs are never capped for location
    assert match(cand(), job(location="Pune, India"), similarity=0.6, weights=Weights()).caps == []


@pytest.mark.parametrize(
    "location",
    [
        "UK - Remote",
        "Remote - Brazil; Sao Paulo, Brazil",
        "Remote-USA",
        "Remote, Canada; Remote, Poland",
        "US-Remote, Chicago, Seattle",
        "Remote, United Kingdom",
        "Remote (EMEA)",
    ],
)
@pytest.mark.parametrize("modes", [["onsite", "hybrid"], ["remote"], []])
def test_remote_restricted_to_another_country_is_capped_whatever_the_mode(location, modes):
    c = cand(work_modes=modes)
    r = match(c, job(work_mode=WorkMode.remote, location=location), similarity=0.6, weights=Weights())
    assert r.score <= 45 and r.caps and r.caps[0]["rule"] == "outside_your_country"


@pytest.mark.parametrize(
    "location", ["Remote", "Worldwide", "Remote (India)", "Remote - APAC", "Remote-Friendly (Travel-Required)", None]
)
def test_open_or_unnamed_remote_is_not_capped(location):
    r = match(cand(), job(work_mode=WorkMode.remote, location=location), similarity=0.6, weights=Weights())
    assert not r.caps


def test_large_seniority_gap_is_capped():
    lead = job(experience_level=ExperienceLevel.lead, employment_type=EmploymentType.full_time)
    r = match(cand(), lead, similarity=0.6, weights=Weights())
    assert r.score <= 55 and any(c["rule"] == "seniority_gap" for c in r.caps)
    mid = job(experience_level=ExperienceLevel.mid, employment_type=EmploymentType.full_time)
    # student vs mid: gap 1 after the student adjustment, so no cap
    assert not match(cand(), mid, similarity=0.6, weights=Weights()).caps


def test_caps_are_configurable():
    from app.services.matching.scorer import Caps

    r = match(
        cand(), job(location="Berlin, Germany", country=None), similarity=0.6, weights=Weights(), caps=Caps(abroad=60)
    )
    assert r.score == min(60, r.weighted_score)


# ------------------------------------------------------------------ experience
def test_fresher_is_not_disqualified_by_years():
    c = cand(effective_years=0.0, project_count=3)
    comp = score_experience(
        c, job(experience_level=ExperienceLevel.entry, employment_type=EmploymentType.full_time, min_years=2)
    )
    # level: student vs entry → gap 0 → 100; years: 2 short → 50 +10 project credit → 60
    assert comp.details["years_fit"] == 60
    assert comp.score == pytest.approx(80)
    assert comp.score > 0


def test_internship_fits_students_and_flags_experienced():
    assert score_experience(cand(), job()).score == 100
    senior = cand(effective_years=8, is_student=False)
    comp = score_experience(senior, job())
    assert comp.score == 55 and comp.concerns


def test_big_level_gap_scores_low_but_not_zero():
    comp = score_experience(
        cand(), job(experience_level=ExperienceLevel.senior, employment_type=EmploymentType.full_time, min_years=6)
    )
    assert 0 < comp.score < 30


def test_declared_level_overrides_resume_estimate():
    c = cand(declared_level=ExperienceLevel.mid, effective_years=0.5)
    comp = score_experience(c, job(experience_level=ExperienceLevel.mid, employment_type=EmploymentType.full_time))
    assert comp.details["candidate_level"] == "mid" and comp.score == 100


def test_phd_requirement_is_a_concern():
    comp = score_experience(
        cand(degrees=["b.e. in computer science"]),
        job(
            experience_level=ExperienceLevel.unknown,
            employment_type=EmploymentType.full_time,
            description="A PhD in machine learning is required.",
        ),
    )
    assert comp.details.get("phd_required") and any("PhD" in c for c in comp.concerns)


def test_unstated_experience_is_neutral():
    comp = score_experience(
        cand(), job(experience_level=ExperienceLevel.unknown, employment_type=EmploymentType.full_time)
    )
    assert comp.score == 70


# ------------------------------------------------------------------ location
def test_location_cases():
    c = cand()
    assert score_location(c, job()).score == 100  # preferred city (synonyms handled below)
    assert score_location(c, job(location="Bangalore")).score == 100
    # Synonyms work in both directions: a "Bangalore" preference matches a "Bengaluru" posting.
    assert score_location(cand(preferred_locations=["Bangalore"]), job(location="Bengaluru, India")).score == 100
    assert score_location(cand(preferred_locations=["Gurgaon"]), job(location="Gurugram, Haryana")).score == 100
    assert score_location(c, job(location="Pune, India")).score == 65
    assert score_location(c, job(location="Berlin, Germany", country=None)).score == 20
    assert score_location(c, job(work_mode=WorkMode.remote, location="Remote (India)")).score == 100
    assert score_location(c, job(work_mode=WorkMode.remote, location="Worldwide")).score == 100
    assert score_location(c, job(work_mode=WorkMode.remote, location="USA only")).score == 35
    remote_only = cand(work_modes=["remote"])
    assert score_location(remote_only, job()).score == 30  # right city, wrong work mode
    onsite_only = cand(work_modes=["onsite"])
    assert score_location(onsite_only, job(work_mode=WorkMode.remote, location="Remote")).score == 40
    assert score_location(cand(preferred_locations=[], work_modes=[], location=None), job()).score == 60


# ------------------------------------------------------------------ preference
def test_role_fit_tokens():
    assert role_fit(["Backend Engineer"], "Backend Engineer Intern")[0] == 1.0
    assert role_fit(["ML Engineer"], "Machine Learning Engineer - Entry Level")[0] == 1.0
    assert role_fit(["Data Analyst"], "Frontend Developer (React)")[0] == 0.0
    assert role_fit([], "x") == (None, None)


def test_preference_uses_feedback_bounded():
    c = cand(employment_types=[], target_roles=[])  # neutral base (60)
    base = score_preference(c, job(), None).score
    liked = score_preference(c, job(), FeedbackSignal(liked_similarity=0.9, liked_count=2)).score
    disliked = score_preference(
        c, job(), FeedbackSignal(disliked_similarity=0.95, disliked_count=1, company_dismissed=True)
    )
    assert liked > base > disliked.score
    assert liked - base <= 15 and base - disliked.score <= 25
    assert any("dismissed" in c for c in disliked.concerns)


def test_employment_type_mismatch():
    comp = score_preference(cand(employment_types=["full_time"], target_roles=[]), job(), None)
    assert comp.score == 20


# ------------------------------------------------------------------ combine
def test_match_combines_with_weights_and_redistributes_missing_semantic():
    w = Weights()
    with_sem = match(cand(), job(), similarity=0.45, weights=w)
    no_sem = match(cand(), job(), similarity=None, weights=w)
    assert sum(with_sem.effective_weights.values()) == pytest.approx(1.0)
    assert no_sem.effective_weights["semantic"] == 0
    assert no_sem.effective_weights["skills"] == pytest.approx(0.30 / 0.80)
    assert with_sem.score == pytest.approx(sum(with_sem.contributions.values()), abs=0.05)
    b = with_sem.breakdown()
    assert set(b["components"]) == {"skills", "experience", "semantic", "location", "preference"}
    assert b["components"]["semantic"]["details"]["cosine_similarity"] == 0.45
    e = with_sem.explanation()
    assert e["skills_missing_required"] == ["Kubernetes"] and e["summary"].endswith(".")


def test_better_fit_scores_higher():
    good = match(cand(), job(), similarity=0.5, weights=Weights())
    bad = match(
        cand(),
        job(
            title="Senior Sales Manager",
            location="Delhi, India",
            employment_type=EmploymentType.full_time,
            experience_level=ExperienceLevel.senior,
            min_years=7,
            skills=[JobSkillIn("salesforce", "Salesforce", REQ)],
        ),
        similarity=0.05,
        weights=Weights(),
    )
    assert good.score > bad.score + 30
    assert 0 <= bad.score <= 100 and 0 <= good.score <= 100


def test_invalid_weights_rejected(settings_env):
    from app.config import Settings

    with pytest.raises(ValueError, match="sum to 1.0"):
        Settings(WEIGHT_SKILLS=0.5)
    settings_env()
