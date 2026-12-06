"""File validation, extraction accuracy, OCR, taxonomy matching and the rules parser."""

from __future__ import annotations

import io
import re
import zipfile

import pytest

from app.services.resume.files import ResumeFileError, extract_text, validate_upload
from app.services.resume.heuristic_parser import parse
from app.services.skills.taxonomy import get_taxonomy
from tests.fixtures.resume_factory import FACTS, build_docx, build_pdf, build_scanned_pdf, resume_text

# Skills that legitimately appear in the fixture beyond the explicit list (from bullets/summary/certs).
ALLOWED_EXTRA = {"caching", "machine learning", "deep learning", "unit testing"}


def _code(fn, *a):
    with pytest.raises(ResumeFileError) as ei:
        fn(*a)
    return ei.value.code


class TestValidation:
    def test_accepts_real_pdf_and_docx(self):
        assert validate_upload(build_pdf()) == "pdf"
        assert validate_upload(build_docx()) == "docx"

    def test_rejects_by_content_not_extension(self):
        assert _code(validate_upload, b"just some text pretending to be a pdf") == "unsupported_type"
        assert _code(validate_upload, b"\x89PNG\r\n\x1a\n" + b"0" * 100) == "unsupported_type"

    def test_rejects_empty_and_oversize(self, monkeypatch):
        assert _code(validate_upload, b"") == "empty_file"
        from app.config import get_settings

        monkeypatch.setenv("MAX_UPLOAD_MB", "1")
        get_settings.cache_clear()
        try:
            assert _code(validate_upload, b"%PDF-" + b"0" * (1024 * 1024 + 10)) == "file_too_large"
        finally:
            get_settings.cache_clear()

    def test_rejects_macro_docx(self):
        buf = io.BytesIO(build_docx())
        out = io.BytesIO()
        with zipfile.ZipFile(buf) as zin, zipfile.ZipFile(out, "w") as zout:
            for item in zin.infolist():
                zout.writestr(item, zin.read(item.filename))
            zout.writestr("word/vbaProject.bin", b"fake macro")
        assert _code(validate_upload, out.getvalue()) == "macro_document"

    def test_rejects_zip_bomb(self):
        buf = io.BytesIO(build_docx())
        out = io.BytesIO()
        with zipfile.ZipFile(buf) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                zout.writestr(item, zin.read(item.filename))
            zout.writestr("word/media/bomb.bin", b"\0" * (60 * 1024 * 1024))
        assert _code(validate_upload, out.getvalue()) == "unsafe_archive"

    def test_rejects_encrypted_pdf(self):
        from pypdf import PdfReader, PdfWriter

        w = PdfWriter()
        for p in PdfReader(io.BytesIO(build_pdf())).pages:
            w.add_page(p)
        w.encrypt("secret")
        buf = io.BytesIO()
        w.write(buf)
        data = buf.getvalue()
        assert _code(extract_text, data, validate_upload(data)) == "encrypted_pdf"

    def test_rejects_too_many_pages(self):
        lines = [f"Line {i} with some filler text for the page" for i in range(800)]
        data = build_pdf(lines)
        assert _code(extract_text, data, "pdf") == "too_many_pages"


@pytest.mark.parametrize("builder", [build_pdf, build_docx], ids=["pdf", "docx"])
def test_extraction_accuracy(builder):
    data = builder()
    doc = extract_text(data, validate_upload(data))
    r = parse(doc.text).resume
    assert r.full_name == FACTS["full_name"]
    assert r.email == FACTS["email"]
    assert re.sub(r"\D", "", r.phone or "") == FACTS["phone_digits"]
    assert r.location and FACTS["location_city"] in r.location
    edu = r.education[0]
    assert edu.institution == FACTS["institution"]
    assert edu.degree and edu.degree.startswith(FACTS["degree_prefix"])
    assert edu.graduation_year == FACTS["graduation_year"]
    assert edu.grade == FACTS["grade"]
    x = r.experience[0]
    assert (x.title, x.company, x.kind) == (
        FACTS["experience_title"],
        FACTS["experience_company"],
        FACTS["experience_kind"],
    )
    assert [p.name for p in r.projects] == FACTS["projects"]
    assert len(r.certifications) == FACTS["certifications"]
    assert len(r.achievements) == FACTS["achievements"]

    from app.services.resume.heuristic_parser import split_sections
    from app.services.resume.parsing import build_skill_evidence

    skills = {s.skill for s in build_skill_evidence(r, split_sections(doc.text))}
    expected = FACTS["skills"]
    recall = len(skills & expected) / len(expected)
    assert recall >= 0.95, sorted(expected - skills)
    assert skills <= expected | ALLOWED_EXTRA, sorted(skills - expected - ALLOWED_EXTRA)


def test_ocr_reads_scanned_pdf():
    from app.services.resume.files import ocr_available

    if not ocr_available():
        pytest.skip("tesseract not installed")
    data = build_scanned_pdf()
    doc = extract_text(data, validate_upload(data))
    assert doc.method == "ocr"
    assert any("OCR" in w for w in doc.warnings)
    r = parse(doc.text).resume
    assert r.email == FACTS["email"]
    assert "Quillstack" in doc.text


def test_scanned_pdf_without_ocr_gives_clear_error(monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("OCR_ENABLED", "false")
    get_settings.cache_clear()
    try:
        assert _code(extract_text, build_scanned_pdf(), "pdf") == "scanned_pdf"
    finally:
        get_settings.cache_clear()


class TestTaxonomy:
    def test_no_false_positives_from_common_words(self):
        t = get_taxonomy()
        text = (
            "Spring 2024 semester. I excel at teamwork and go to meetups. Objective-C is not C. "
            "Julia Roberts was my mentor. A rusty bicycle and a swift reply."
        )
        assert {m.name for m in t.find(text)} == set()

    def test_ambiguous_short_names_only_in_skills_section(self):
        t = get_taxonomy()
        assert {m.name for m in t.find("Languages: C, Go, R", skills_section=True)} == {"c", "go", "r"}
        assert {m.name for m in t.find("Languages: C, Go, R")} == set()

    def test_cpp_and_csharp_are_distinct_from_c(self):
        t = get_taxonomy()
        assert [m.name for m in t.find("C++ and C# and C/C++", skills_section=True)] == ["c++", "c#", "c", "c++"]

    def test_normalize_aliases(self):
        t = get_taxonomy()
        assert t.normalize("ReactJS") == "react"
        assert t.normalize("postgres") == "postgresql"
        assert t.normalize("k8s") == "kubernetes"
        assert t.normalize("ML") == "machine learning"
        assert t.normalize("totally unknown thing") is None


def test_rules_parser_never_invents_values():
    text = resume_text()
    r = parse(text).resume
    flat = [
        r.full_name,
        r.email,
        r.location,
        *(e.institution for e in r.education),
        *(x.company for x in r.experience),
        *(p.name for p in r.projects),
    ]
    for v in filter(None, flat):
        assert v in text, v


# ---------------------------------------------------------------- parser fixes found by the parsing evaluation
def test_degree_abbreviations_need_word_boundaries():
    from app.services.resume import heuristic_parser as h

    [e] = h.parse_education(["Seaview University, Mumbai", "Master of Technology (M.Tech), AI, 2023 - 2025"])
    assert e.degree == "Master of Technology" and e.location == "Mumbai" and e.graduation_year == 2025


def test_one_line_education_keeps_only_the_institution():
    from app.services.resume import heuristic_parser as h

    a, b = h.parse_education(
        ["M.Sc. Data Science — Riverside Institute of Technology — 2024", "B.Sc. Statistics — Hillcrest College — 2022"]
    )
    assert (a.institution, a.degree, a.graduation_year) == ("Riverside Institute of Technology", "M.Sc.", 2024)
    assert b.institution == "Hillcrest College"


def test_projects_written_one_per_line_are_separate():
    from app.services.resume import heuristic_parser as h

    names = [
        p.name
        for p in h.parse_projects(["Churn Predictor: boosting model.", "Air Quality Dashboard: Streamlit app."], [])
    ]
    assert names == ["Churn Predictor", "Air Quality Dashboard"]
    numbered = h.parse_projects(
        ["1. Portfolio Builder (Next.js) - site generator", "2. Expense Splitter (React) - bills"], []
    )
    assert [p.name for p in numbered] == ["Portfolio Builder", "Expense Splitter"]
    # Ordinary achievement bullets under one project are not split.
    one = h.parse_projects(
        ["Job Tracker", "- Built REST APIs with FastAPI - deployed on Render", "- Added tests: 40 cases"], []
    )
    assert len(one) == 1 and len(one[0].bullets) == 2


def test_name_with_title_and_inline_skills_heading():
    from app.services.resume import heuristic_parser as h

    r = h.parse("Vikram Rao — Full Stack Developer\nMysuru | v@example.com\n\nSkills: React, Django, PostgreSQL")
    assert r.resume.full_name == "Vikram Rao"
    assert {"React", "Django", "PostgreSQL"} <= set(r.resume.skills)
