"""Render a parsed resume version to clean, single-column, ATS-friendly DOCX and PDF.

Only content from the version's parsed data is rendered; nothing is added.
"""

from __future__ import annotations

import io
from pathlib import Path

from app.services.resume.schemas import ParsedResume

FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"


def _contact_line(r: ParsedResume) -> str:
    return "  |  ".join(x for x in [r.location, r.email, r.phone, *r.links] if x)


def _edu_lines(r: ParsedResume) -> list[tuple[str, str]]:
    out = []
    for e in r.education:
        left = ", ".join(x for x in [e.degree, e.field_of_study] if x)
        title = e.institution or left
        sub = " · ".join(x for x in [left if e.institution else None, e.grade] if x)
        years = "–".join(str(y) for y in [e.start_year, e.graduation_year] if y)
        out.append((f"{title}" + (f"  ({years})" if years else ""), sub))
    return out


def _sections(r: ParsedResume) -> list[tuple[str, list[tuple[str, str | None, list[str]]]]]:
    """[(heading, [(title, subtitle, bullets)])]"""
    secs: list[tuple[str, list[tuple[str, str | None, list[str]]]]] = []
    if r.summary:
        secs.append(("Summary", [("", None, [r.summary])]))
    if r.education:
        secs.append(("Education", [(t, s or None, []) for t, s in _edu_lines(r)]))
    if r.experience:
        items = []
        for x in r.experience:
            dates = " – ".join(d for d in [x.start, x.end] if d)
            title = " · ".join(t for t in [x.title, x.company] if t)
            items.append((title, dates or None, x.bullets))
        secs.append(("Experience", items))
    if r.projects:
        items = []
        for p in r.projects:
            sub = ", ".join(p.technologies) if p.technologies else None
            bl = ([p.description] if p.description else []) + p.bullets
            items.append((p.name or "", sub, bl))
        secs.append(("Projects", items))
    if r.skills:
        secs.append(("Skills", [("", None, [", ".join(r.skills)])]))
    if r.certifications:
        secs.append(
            (
                "Certifications",
                [(" · ".join(str(x) for x in [c.name, c.issuer, c.year] if x), None, []) for c in r.certifications],
            )
        )
    if r.achievements:
        secs.append(("Achievements", [("", None, r.achievements)]))
    return secs


def to_docx(r: ParsedResume) -> bytes:
    import docx
    from docx.shared import Pt

    d = docx.Document()
    style = d.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)
    d.add_heading(r.full_name or "Resume", level=0)
    if c := _contact_line(r):
        d.add_paragraph(c)
    for heading, items in _sections(r):
        d.add_heading(heading, level=1)
        for title, sub, bullets in items:
            if title:
                p = d.add_paragraph()
                p.add_run(title).bold = True
                if sub:
                    p.add_run(f"   {sub}")
            is_list = heading not in ("Summary", "Skills")
            for b in bullets:
                d.add_paragraph(b, style="List Bullet" if is_list else None)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def to_pdf(r: ParsedResume) -> bytes:
    from fpdf import FPDF

    pdf = FPDF(format="A4")
    pdf.set_margins(16, 14, 16)
    pdf.set_auto_page_break(True, margin=14)
    pdf.add_font("DejaVu", "", str(FONT_DIR / "DejaVuSans.ttf"))
    pdf.add_font("DejaVu", "B", str(FONT_DIR / "DejaVuSans-Bold.ttf"))
    pdf.add_page()
    w = pdf.w - pdf.l_margin - pdf.r_margin
    pdf.set_font("DejaVu", "B", 17)
    pdf.cell(w, 9, r.full_name or "Resume", new_x="LMARGIN", new_y="NEXT")
    if c := _contact_line(r):
        pdf.set_font("DejaVu", "", 9)
        pdf.multi_cell(w, 5, c, new_x="LMARGIN", new_y="NEXT")
    for heading, items in _sections(r):
        pdf.ln(3)
        pdf.set_font("DejaVu", "B", 11)
        pdf.cell(w, 6, heading, new_x="LMARGIN", new_y="NEXT")
        y = pdf.get_y()
        pdf.set_draw_color(180, 188, 204)
        pdf.line(pdf.l_margin, y, pdf.l_margin + w, y)
        pdf.ln(1.5)
        for title, sub, bullets in items:
            if title:
                pdf.set_font("DejaVu", "B", 10)
                pdf.multi_cell(w, 5.2, title, new_x="LMARGIN", new_y="NEXT")
                if sub:
                    pdf.set_font("DejaVu", "", 9)
                    pdf.multi_cell(w, 4.8, sub, new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("DejaVu", "", 9.5)
            plain = heading in ("Summary", "Skills")
            for b in bullets:
                if plain:
                    pdf.multi_cell(w, 5, b, new_x="LMARGIN", new_y="NEXT")
                else:
                    pdf.set_x(pdf.l_margin + 2)
                    pdf.multi_cell(w - 2, 5, f"•  {b}", new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
    return bytes(pdf.output())
