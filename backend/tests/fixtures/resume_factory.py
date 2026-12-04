"""Builds a fictional test resume as real PDF and DOCX bytes.

The person, institutions and companies here are invented for tests. `FACTS` lists what a correct
parser should find, so tests can measure extraction accuracy rather than just "did not crash".
"""

from __future__ import annotations

import io
from datetime import UTC, datetime
from pathlib import Path

FONT_DIR = Path(__file__).resolve().parents[2] / "app" / "assets" / "fonts"

HEADER = [
    "Asha Rao",
    "Bengaluru, Karnataka | asha.rao.dev@example.com | +91 98450 12345",
    "github.com/asha-rao-dev | linkedin.com/in/asha-rao-dev",
]

SECTIONS: list[tuple[str, list[str]]] = [
    (
        "SUMMARY",
        [
            "Final-year computer science student focused on backend systems and applied machine learning, "
            "looking for entry-level backend or ML engineering roles."
        ],
    ),
    (
        "EDUCATION",
        [
            "Northfield Institute of Technology, Bengaluru",
            "B.E. in Computer Science and Engineering   2022 - 2026   CGPA: 8.4/10",
            "Lakeside Pre-University College   2020 - 2022   92%",
        ],
    ),
    (
        "EXPERIENCE",
        [
            "Backend Engineering Intern | Quillstack Labs | Jun 2025 - Aug 2025",
            "• Built 6 REST APIs in FastAPI backed by PostgreSQL, serving 1,200 daily requests",
            "• Reduced report generation time by 40% by adding Redis caching",
            "• Worked on unit tests with Pytest",
        ],
    ),
    (
        "PROJECTS",
        [
            "Campus Ride Share | Python, Django, PostgreSQL, Docker",
            "• Designed a ride-matching service used by 300 students in the first month",
            "• Containerised the app with Docker and deployed it on AWS EC2",
            "Leaf Disease Classifier | PyTorch, OpenCV",
            "• Trained a CNN on 8,000 leaf images reaching 91% validation accuracy",
            "• Responsible for data cleaning",
        ],
    ),
    (
        "TECHNICAL SKILLS",
        [
            "Languages: Python, Java, C, SQL, JavaScript",
            "Frameworks: FastAPI, Django, React",
            "Tools: Git, Docker, Linux, Postman",
            "ML: PyTorch, scikit-learn, Pandas, NumPy",
        ],
    ),
    (
        "CERTIFICATIONS",
        [
            "• Deep Learning Specialization - Coursera 2024",
            "• AWS Cloud Practitioner Essentials - AWS Training 2025",
        ],
    ),
    (
        "ACHIEVEMENTS",
        [
            "• Finalist, Smart India Hackathon 2024",
            "• Solved 400+ problems on LeetCode",
        ],
    ),
]

FACTS = {
    "full_name": "Asha Rao",
    "email": "asha.rao.dev@example.com",
    "phone_digits": "919845012345",
    "location_city": "Bengaluru",
    "institution": "Northfield Institute of Technology",
    "degree_prefix": "B.E",
    "graduation_year": 2026,
    "grade": "CGPA: 8.4/10",
    "experience_title": "Backend Engineering Intern",
    "experience_company": "Quillstack Labs",
    "experience_kind": "internship",
    "projects": ["Campus Ride Share", "Leaf Disease Classifier"],
    "skills": {
        "python",
        "java",
        "c",
        "sql",
        "javascript",
        "fastapi",
        "django",
        "react",
        "git",
        "docker",
        "linux",
        "postman",
        "pytorch",
        "scikit-learn",
        "pandas",
        "numpy",
        "postgresql",
        "redis",
        "rest apis",
        "pytest",
        "opencv",
        "aws",
        "ec2",
        "cnn",
    },
    "certifications": 2,
    "achievements": 2,
}


def _lines() -> list[str]:
    out = list(HEADER) + [""]
    for title, body in SECTIONS:
        out.append(title)
        out.extend(body)
        out.append("")
    return out


def resume_text() -> str:
    return "\n".join(_lines())


def build_pdf(lines: list[str] | None = None) -> bytes:
    from fpdf import FPDF

    pdf = FPDF(format="A4")
    # Fixed timestamp so the same content always produces identical bytes (and the same hash).
    pdf.set_creation_date(datetime(2026, 1, 1, tzinfo=UTC))
    pdf.set_auto_page_break(True, margin=15)
    pdf.add_page()
    pdf.add_font("DejaVu", "", str(FONT_DIR / "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", str(FONT_DIR / "DejaVuSans-Bold.ttf"))
    headings = {t for t, _ in SECTIONS}
    for i, line in enumerate(lines if lines is not None else _lines()):
        if i == 0:
            pdf.set_font("DejaVu", "B", 18)
        elif line in headings:
            pdf.set_font("DejaVu", "B", 12)
        else:
            pdf.set_font("DejaVu", "", 10)
        if line:
            pdf.multi_cell(0, 6, line, new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.ln(3)
    return bytes(pdf.output())


def build_docx() -> bytes:
    import docx

    d = docx.Document()
    d.add_heading(HEADER[0], level=0)
    for line in HEADER[1:]:
        d.add_paragraph(line)
    for title, body in SECTIONS:
        d.add_heading(title.title(), level=1)
        for line in body:
            if line.startswith("• "):
                d.add_paragraph(line[2:], style="List Bullet")
            else:
                d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def build_scanned_pdf() -> bytes:
    """A PDF whose only content is an image of text (no text layer), to exercise OCR."""
    from fpdf import FPDF
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1654, 2339), "white")  # A4 at 200 dpi
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(FONT_DIR / "DejaVuSans.ttf"), 30)
    y = 120
    for line in _lines():
        if line:
            draw.text((120, y), line[:85], fill="black", font=font)
        y += 48
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    pdf = FPDF(format="A4")
    pdf.add_page()
    pdf.image(buf, x=0, y=0, w=210, h=297)
    return bytes(pdf.output())
