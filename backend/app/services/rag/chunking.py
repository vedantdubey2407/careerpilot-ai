"""Split documents into retrievable chunks with metadata.

Resumes are split by section, keeping each role / project / degree entry together (an entry is
never cut mid-way unless it alone exceeds the limit). The resume header (name, email, phone,
links) is never indexed: contact details have no business in an LLM prompt.
Other documents are split on paragraph boundaries with a small overlap.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.services.resume.heuristic_parser import group_entries, split_sections

MAX_CHARS = 900
OVERLAP = 120
# Bump when chunk text changes, so existing indexes are rebuilt on the next sync.
CHUNKER_VERSION = "2"
# Contextual headers: each chunk says what it is. Without them, "my internship" matched a saved
# internship *posting* above the internship on the user's own resume (real-model eval, 2026-12-06).
# Headers avoid filler words ("my", "I"), which would otherwise match almost any question.
SECTION_CONTEXT = {
    "summary": "summary, target roles",
    "experience": "work experience, jobs, internships",
    "projects": "projects built",
    "education": "education, degrees, colleges, grades",
    "skills": "technical skills",
    "certifications": "certifications, courses",
    "achievements": "achievements, awards, hackathons",
}
SECTION_TITLES = {
    "summary": "Summary",
    "experience": "Experience",
    "projects": "Projects",
    "education": "Education",
    "skills": "Skills",
    "certifications": "Certifications",
    "achievements": "Achievements",
}


@dataclass
class Chunk:
    content: str
    meta: dict = field(default_factory=dict)


def _clean(text: str) -> str:
    text = text.replace(" ", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _pack(pieces: list[str], max_chars: int = MAX_CHARS, overlap: int = OVERLAP) -> list[str]:
    """Greedy packing of pieces (paragraphs / entries) into chunks, splitting oversize pieces."""
    out: list[str] = []
    cur = ""
    for p in pieces:
        p = p.strip()
        if not p:
            continue
        while len(p) > max_chars:  # an oversize piece: cut on a sentence/space boundary
            cut = p.rfind(". ", 0, max_chars)
            cut = cut + 1 if cut > max_chars // 2 else p.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars
            if cur:
                out.append(cur)
                cur = ""
            out.append(p[:cut].strip())
            p = p[max(0, cut - overlap) :].strip()
        if cur and len(cur) + 2 + len(p) > max_chars:
            out.append(cur)
            tail = cur[-overlap:]
            sp = tail.find(" ")
            cur = (tail[sp + 1 :] + "\n\n" if sp != -1 else "") + p
        else:
            cur = f"{cur}\n\n{p}" if cur else p
    if cur:
        out.append(cur)
    return out


def chunk_resume(text: str) -> list[Chunk]:
    secs = split_sections(_clean(text))
    chunks: list[Chunk] = []
    for name in secs.order:
        lines = secs.by_name.get(name, [])
        title = SECTION_TITLES.get(name, secs.raw_headings.get(name, name.title()))
        entries = group_entries(lines)
        pieces = ["\n".join([*head, *bullets]).strip() for head, bullets in entries] or ["\n".join(lines)]
        header = f"Resume, {title}" + (f": {SECTION_CONTEXT[name]}" if name in SECTION_CONTEXT else "")
        for i, body in enumerate(_pack(pieces)):
            chunks.append(Chunk(f"{header}\n{body}", {"section": name, "section_title": title, "part": i}))
    if not chunks and text.strip():
        # No recognisable headings: fall back to paragraphs, still skipping the first block (header).
        paras = [p for p in re.split(r"\n\s*\n", _clean(text))][1:]
        chunks = [
            Chunk(c, {"section": "body", "section_title": "Resume", "part": i}) for i, c in enumerate(_pack(paras))
        ]
    return chunks


def chunk_text(text: str, *, title: str, meta: dict | None = None) -> list[Chunk]:
    paras = re.split(r"\n\s*\n|\n(?=[•\-*]\s)", _clean(text))
    return [Chunk(f"{title}\n{c}", {**(meta or {}), "part": i}) for i, c in enumerate(_pack(paras))]


def chunk_job(
    description: str, *, title: str, company: str, location: str | None, meta: dict | None = None
) -> list[Chunk]:
    """A saved posting, labelled as a posting (not something the user did)."""
    head = f"Saved job posting: {title} at {company}" + (f" ({location})" if location else "")
    return chunk_text(description, title=head, meta=meta)
