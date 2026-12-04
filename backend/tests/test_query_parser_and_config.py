from __future__ import annotations

import pytest

from app.models.enums import EmploymentType, ExperienceLevel, WorkMode
from app.services.jobs.query_parser import parse_query


def test_spec_example_query():
    p = parse_query(
        "Find entry-level Python backend internships in Bangalore or remote India requiring FastAPI and SQL"
    ).criteria
    assert p.text == "python backend"
    assert p.employment_types == [EmploymentType.internship]
    assert ExperienceLevel.entry in p.experience_levels
    assert p.locations == ["Bengaluru", "India"] and p.remote_ok and p.work_modes == []
    assert p.skills == ["fastapi", "sql"]


@pytest.mark.parametrize(
    ("q", "check"),
    [
        (
            "remote ML engineer posted this week",
            lambda c: c.work_modes == [WorkMode.remote] and c.posted_within_days == 7,
        ),
        (
            "data analyst hyderabad",
            lambda c: c.locations == ["Hyderabad"] and not c.remote_ok and c.text == "data analyst",
        ),
        ("senior devops", lambda c: c.experience_levels == [ExperienceLevel.senior]),
        ("frontend developer pune hybrid", lambda c: c.work_modes == [WorkMode.hybrid] and c.locations == ["Pune"]),
        (
            "gurgaon full-time java",
            lambda c: c.locations == ["Gurugram"] and c.employment_types == [EmploymentType.full_time],
        ),
        ("python", lambda c: c.text == "python" and c.skills == []),
    ],
)
def test_parser_cases(q, check):
    assert check(parse_query(q).criteria), parse_query(q).criteria


def test_list_settings_accept_csv_and_json(monkeypatch):
    from app.config import Settings

    monkeypatch.setenv("GREENHOUSE_BOARDS", "stripe, figma")
    monkeypatch.setenv("CORS_ORIGINS", '["http://a", "http://b"]')
    monkeypatch.setenv("ADZUNA_QUERIES", "python developer|bangalore,data analyst|india")
    s = Settings()
    assert s.GREENHOUSE_BOARDS == ["stripe", "figma"]
    assert s.CORS_ORIGINS == ["http://a", "http://b"]
    assert s.ADZUNA_QUERIES == ["python developer|bangalore", "data analyst|india"]
