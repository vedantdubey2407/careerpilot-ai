"""Deterministic resume parser.

This is the baseline that always runs, with or without an LLM. It is precise on contact details,
links, dates, grades and taxonomy skills, and best-effort on free-form structure (company vs. title).
Every value it returns is a substring, or a direct normalisation, of the source text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.services.resume.schemas import (
    CertificationItem,
    EducationItem,
    ExperienceItem,
    ParsedResume,
    ProjectItem,
)

# ---------------------------------------------------------------- sections

HEADINGS: dict[str, str] = {}
for canonical, variants in {
    "summary": [
        "summary",
        "professional summary",
        "profile",
        "career objective",
        "objective",
        "about me",
        "about",
        "profile summary",
        "career summary",
    ],
    "education": [
        "education",
        "academic background",
        "academics",
        "educational qualifications",
        "qualifications",
        "academic qualifications",
        "education and training",
    ],
    "experience": [
        "experience",
        "work experience",
        "professional experience",
        "employment",
        "employment history",
        "internships",
        "internship",
        "internship experience",
        "work history",
        "industry experience",
        "experience and internships",
    ],
    "projects": [
        "projects",
        "academic projects",
        "personal projects",
        "key projects",
        "technical projects",
        "selected projects",
        "project work",
        "major projects",
    ],
    "skills": [
        "skills",
        "technical skills",
        "skills and tools",
        "skills & tools",
        "core skills",
        "technologies",
        "tech stack",
        "technical proficiency",
        "key skills",
        "skill set",
        "skillset",
        "tools and technologies",
        "tools & technologies",
        "competencies",
    ],
    "certifications": [
        "certifications",
        "certificates",
        "certification",
        "licenses and certifications",
        "courses and certifications",
        "courses",
        "online courses",
        "certifications and courses",
    ],
    "achievements": [
        "achievements",
        "awards",
        "honors",
        "honours",
        "accomplishments",
        "awards and achievements",
        "achievements and awards",
        "honors and awards",
        "awards & achievements",
        "achievements & awards",
    ],
    "activities": [
        "extracurricular activities",
        "extra-curricular activities",
        "activities",
        "leadership",
        "positions of responsibility",
        "volunteering",
        "volunteer experience",
    ],
    "publications": ["publications", "research", "research papers"],
    "languages_spoken": ["languages known", "spoken languages"],
    "interests": ["interests", "hobbies"],
}.items():
    for v in variants:
        HEADINGS[v] = canonical

_BULLET = re.compile(r"^\s*(?:•|-|\*|–|▪|◦|\d+[.)])\s+")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\d)(?:\+\d{1,3}[\s-]?)?(?:\(\d{2,5}\)[\s-]?)?\d[\d\s-]{8,14}\d(?!\d)")
_URL = re.compile(
    r"(?:https?://[^\s|,;)]+|(?:www\.)?(?:github\.com|linkedin\.com/in|gitlab\.com|leetcode\.com|kaggle\.com|"
    r"codeforces\.com/profile|medium\.com|behance\.net)/[^\s|,;)]+)",
    re.IGNORECASE,
)
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATE = rf"(?:{_MONTH}\s*'?\d{{2,4}}|\d{{1,2}}/\d{{4}}|(?:19|20)\d{{2}})"
_RANGE = re.compile(
    rf"(?P<start>{_DATE})\s*(?:-|–|—|to|until)\s*(?P<end>{_DATE}|present|current|now|ongoing|till date)",
    re.IGNORECASE,
)
_SINGLE_DATE = re.compile(_DATE, re.IGNORECASE)
_YEAR = re.compile(r"(?<!\d)(19[5-9]\d|20\d{2})(?!\d)")
_GRADE = re.compile(
    r"(?<![\d.])(?:(?:c?gpa|sgpa|cpi)\s*[:\-]?\s*\d{1,2}(?:\.\d{1,2})?(?:\s*/\s*\d{1,2}(?:\.\d+)?)?"
    r"|\d{1,2}(?:\.\d{1,2})?\s*(?:/\s*10\s*)?(?:c?gpa|cpi)"
    r"|\d{2}(?:\.\d{1,2})?\s*%)",
    re.IGNORECASE,
)
_DEGREE = re.compile(
    r"(?<![A-Za-z])(B\.?\s?E\.?(?=[\s,(]|$)|B\.?\s?Tech\.?|M\.?\s?Tech\.?|B\.?\s?Sc\.?|M\.?\s?Sc\.?|B\.?\s?S\.?(?=[\s,(]|$)|"
    r"M\.?\s?S\.?(?=[\s,(]|$)|Bachelor(?:'s)?(?: of [A-Za-z ]+)?|Master(?:'s)?(?: of [A-Za-z ]+)?|Ph\.?\s?D\.?|"
    r"Diploma(?: in [A-Za-z ]+)?|(?:MBA|BCA|MCA|BBA)(?![A-Za-z])|B\.?\s?Com|"
    r"Class (?:XII|X|12|10)(?:th)?|12th|10th|HSC|SSC|PUC|"
    r"(?:Higher |Senior )?Secondary(?: School)?(?: Certificate| Education)?|Intermediate)",
    re.IGNORECASE,
)
_INSTITUTION = re.compile(
    r"\b(university|institute|college|school|academy|vidyalaya|polytechnic|iit|nit|iiit|bits|campus)\b", re.IGNORECASE
)
_ROLE_WORDS = re.compile(
    r"\b(intern|internship|engineer|developer|analyst|scientist|assistant|lead|manager|associate|trainee|"
    r"researcher|consultant|designer|architect|programmer|administrator|specialist|fellow|apprentice|sde|swe|"
    r"member|head|coordinator|volunteer|founder|co-founder|tutor|teaching assistant)\b",
    re.IGNORECASE,
)
_CITIES = {
    "bengaluru",
    "bangalore",
    "mumbai",
    "pune",
    "hyderabad",
    "chennai",
    "delhi",
    "new delhi",
    "noida",
    "gurugram",
    "gurgaon",
    "kolkata",
    "ahmedabad",
    "jaipur",
    "kochi",
    "coimbatore",
    "mysuru",
    "mysore",
    "indore",
    "bhopal",
    "chandigarh",
    "lucknow",
    "nagpur",
    "visakhapatnam",
    "thiruvananthapuram",
    "mangaluru",
    "goa",
    "remote",
    "london",
    "new york",
    "san francisco",
    "seattle",
    "berlin",
    "singapore",
    "dubai",
    "toronto",
    "sydney",
}


@dataclass
class Sections:
    header: list[str] = field(default_factory=list)
    by_name: dict[str, list[str]] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)
    raw_headings: dict[str, str] = field(default_factory=dict)


def _heading_key(line: str) -> str | None:
    s = line.strip().strip(":").strip()
    if not s or len(s) > 45 or _BULLET.match(line):
        return None
    key = re.sub(r"\s+", " ", re.sub(r"[^a-z& ]", "", s.lower())).strip()
    if key in HEADINGS:
        return HEADINGS[key]
    return None


def split_sections(text: str) -> Sections:
    sec = Sections()
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        key = _heading_key(line)
        inline = re.match(r"^([A-Za-z &/]{3,30}):\s+(\S.*)$", line)
        if not key and inline and current != "skills" and _heading_key(inline.group(1)) == "skills":
            # "Skills: Python, SQL" on one line: a heading with its content after the colon.
            key, line = "skills", inline.group(2)
            if key not in sec.by_name:
                sec.by_name[key] = []
                sec.order.append(key)
                sec.raw_headings[key] = inline.group(1)
            current = key
            sec.by_name[key].append(line)
            continue
        if key:
            current = key
            if key not in sec.by_name:
                sec.by_name[key] = []
                sec.order.append(key)
                sec.raw_headings[key] = line.strip(":").strip()
            continue
        if current is None:
            if line:
                sec.header.append(line)
        else:
            sec.by_name[current].append(line)
    return sec


def _is_bullet(line: str) -> bool:
    return bool(_BULLET.match(line))


def _strip_bullet(line: str) -> str:
    return _BULLET.sub("", line).strip()


def group_entries(lines: list[str]) -> list[tuple[list[str], list[str]]]:
    """Group section lines into (header_lines, bullet_lines) entries.

    A non-bullet line after bullets starts a new entry. Long non-bullet lines directly after a
    header are treated as description bullets (common in resumes without bullet glyphs).
    """
    entries: list[tuple[list[str], list[str]]] = []
    head: list[str] = []
    bullets: list[str] = []
    for line in lines:
        if not line.strip():
            if head or bullets:
                entries.append((head, bullets))
                head, bullets = [], []
            continue
        if _is_bullet(line):
            bullets.append(_strip_bullet(line))
        else:
            if bullets:
                entries.append((head, bullets))
                head, bullets = [], []
            if head and len(line.split()) > 12:
                bullets.append(line.strip())
            else:
                head.append(line.strip())
    if head or bullets:
        entries.append((head, bullets))
    # Merge entries that are only a continuation (no header) into the previous one.
    merged: list[tuple[list[str], list[str]]] = []
    for h, b in entries:
        if not h and merged:
            merged[-1][1].extend(b)
        else:
            merged.append((h, b))
    return merged


# ---------------------------------------------------------------- fields


def find_emails(text: str) -> list[str]:
    return list(dict.fromkeys(m.group(0).rstrip(".") for m in _EMAIL.finditer(text)))


def find_phones(text: str) -> list[str]:
    out: list[str] = []
    for m in _PHONE.finditer(text):
        val = m.group(0).strip()
        digits = re.sub(r"\D", "", val)
        if 10 <= len(digits) <= 13 and not _YEAR.fullmatch(val) and not re.search(r"\d{4}\s*-\s*\d{4}$", val):
            if val not in out:
                out.append(val)
    return out


def find_links(text: str) -> list[str]:
    links: list[str] = []
    for m in _URL.finditer(text):
        u = m.group(0).rstrip(".")
        if "@" in u:
            continue
        if u.lower() not in (x.lower() for x in links):
            links.append(u)
    return links


def _guess_name(header: list[str]) -> str | None:
    for line in header[:4]:
        cand = re.split(r"\s{3,}|\||\s+[—–]\s+|\s+-\s+|\s*·\s*", line)[0].strip()
        if (
            2 <= len(cand.split()) <= 5
            and not re.search(r"[\d@/:]|resume|curriculum|vitae", cand, re.IGNORECASE)
            and re.fullmatch(r"[A-Za-z][A-Za-z .'-]+", cand)
        ):
            return cand.title() if cand.isupper() else cand
    return None


def _guess_location(header: list[str]) -> tuple[str | None, float]:
    for line in header[:6]:
        cleaned = _URL.sub(" ", _PHONE.sub(" ", _EMAIL.sub(" ", line)))
        for seg in re.split(r"\s*[|•·]\s*|\s{3,}", cleaned):
            seg = seg.strip(" ,;-")
            if not seg or re.search(r"\d", seg) or len(seg) > 60:
                continue
            first = seg.split(",")[0].strip().lower()
            if first in _CITIES:
                return seg, 0.7
            if re.fullmatch(r"[A-Z][a-zA-Z]+(?: [A-Z][a-zA-Z]+)?, [A-Z][a-zA-Z ]+", seg):
                return seg, 0.4
    return None, 0.0


def _dates(text: str) -> tuple[str | None, str | None, str]:
    m = _RANGE.search(text)
    if m:
        start, end = m.group("start").strip(), m.group("end").strip()
        end = "Present" if end.lower() in {"present", "current", "now", "ongoing", "till date"} else end
        return start, end, (text[: m.start()] + text[m.end() :]).strip(" |,–-()")
    m2 = _SINGLE_DATE.search(text)
    if m2 and len(text) > len(m2.group(0)) + 3:
        return None, m2.group(0), (text[: m2.start()] + text[m2.end() :]).strip(" |,–-()")
    return None, None, text


def _split_parts(s: str) -> list[str]:
    return [p.strip(" ,|") for p in re.split(r"\s+[|–—-]\s+|\s*\|\s*|,\s+|\s{3,}|\s+at\s+", s) if p.strip(" ,|")]


def parse_experience(lines: list[str]) -> list[ExperienceItem]:
    items: list[ExperienceItem] = []
    for head, bullets in group_entries(lines):
        if not head:
            continue
        joined = "  |  ".join(head)
        start, end, rest = _dates(joined)
        loc = None
        parts = _split_parts(rest)
        for p in list(parts):
            if p.lower().split(",")[0].strip() in _CITIES:
                loc = p
                parts.remove(p)
        title = next((p for p in parts if _ROLE_WORDS.search(p)), None)
        company = next((p for p in parts if p != title), None)
        if title is None and company is None:
            continue
        kind = "internship" if re.search(r"\bintern", joined, re.IGNORECASE) else ("job" if title else "other")
        items.append(
            ExperienceItem(company=company, title=title, kind=kind, start=start, end=end, location=loc, bullets=bullets)
        )
    return items


def parse_education(lines: list[str]) -> list[EducationItem]:
    items: list[EducationItem] = []
    entries = group_entries(lines)
    # Education is often written without bullets: one entry per institution line.
    flat: list[list[str]] = []
    for head, bullets in entries:
        block = head + bullets
        cur: list[str] = []
        for line in block:
            if _INSTITUTION.search(line) and cur and any(_INSTITUTION.search(x) for x in cur):
                flat.append(cur)
                cur = []
            cur.append(line)
        if cur:
            flat.append(cur)
    for block in flat:
        text = " | ".join(block)
        inst = None
        edu_loc = None
        for line in block:
            if _INSTITUTION.search(line):
                # One-line entries ("B.Sc. Statistics — Hillcrest College — 2022", "BCA, Northgate Institute,
                # New Delhi, 2025"): keep only the segment that names the institution.
                segs = [x.strip() for x in re.split(r"\s{3,}|\s+[|—–]\s+|\s+-\s+|\s*,\s*", line) if x.strip()]
                idx = next(i for i, x in enumerate(segs) if _INSTITUTION.search(x))
                inst = _RANGE.sub("", segs[idx]).strip(" ,|–-")
                inst = re.sub(_GRADE, "", inst).strip(" ,|–-")
                if idx + 1 < len(segs) and segs[idx + 1].lower() in _CITIES:
                    edu_loc = segs[idx + 1]
                break
        deg_m = _DEGREE.search(text)
        degree = deg_m.group(0).strip() if deg_m else None
        field = None
        if deg_m:
            after = text[deg_m.end() :]
            fm = re.match(r"\s*(?:in|\(|,|-|–)\s*([A-Za-z&/ ]{3,80}?)(?:\)|,|\||\s{2,}|$|\s(?:19|20)\d{2})", after)
            if fm:
                field = fm.group(1).strip()
        grade_m = _GRADE.search(text)
        years = sorted({int(y) for y in _YEAR.findall(text)})
        if not (inst or degree):
            continue
        if inst and "," in inst and inst.rsplit(",", 1)[1].strip().lower() in _CITIES:
            inst, edu_loc = (x.strip() for x in inst.rsplit(",", 1))
        items.append(
            EducationItem(
                institution=inst,
                degree=degree,
                field_of_study=field,
                start_year=years[0] if len(years) > 1 else None,
                graduation_year=years[-1] if years else None,
                grade=grade_m.group(0).strip() if grade_m else None,
                location=edu_loc,
            )
        )
    return items


_ONE_LINE_PROJECT = re.compile(r"^[A-Z0-9][\w'&+.#/-]*(?: [\w'&+.#/-]+){0,5}?(?:\s*\(|:\s|\s[—–-]\s)")
_ACTION = re.compile(
    r"^(built|developed|implemented|created|designed|used|wrote|added|trained|deployed|led|worked|improved|"
    r"reduced|integrated|managed|automated|optimi[sz]ed|migrated|set up|maintained)\b",
    re.IGNORECASE,
)


def parse_projects(lines: list[str], links_in_doc: list[str]) -> list[ProjectItem]:  # noqa: ARG001
    from app.services.skills.taxonomy import get_taxonomy

    tax = get_taxonomy()
    items: list[ProjectItem] = []
    entries: list[tuple[list[str], list[str]]] = []
    for head, bullets in group_entries(lines):
        # Several projects written one per line ("Name: description", "Name — tech — description",
        # "1. Name (tech) - description") arrive as one entry; split them.
        if len(head) > 1 and all(_ONE_LINE_PROJECT.match(h) and not _SINGLE_DATE.match(h) for h in head):
            entries.extend(([h], []) for h in head[:-1])
            entries.append(([head[-1]], bullets))
        elif (
            not head and len(bullets) > 1 and all(_ONE_LINE_PROJECT.match(b) and not _ACTION.match(b) for b in bullets)
        ):
            entries.extend(([b], []) for b in bullets)
        else:
            entries.append((head, bullets))
    for head, bullets in entries:
        if not head and not bullets:
            continue
        header = head[0] if head else bullets[0]
        _, _, header_nodate = _dates(header)
        name = re.split(r"\s+[|–—]\s+|\s*\|\s*|\s+-\s+|:\s+|\s{3,}|\s*\(", header_nodate)[0].strip(" :|")
        block = "\n".join(head + bullets)
        techs = list(dict.fromkeys(tax.display(m.name) for m in tax.find(block)))
        link_m = _URL.search(block)
        desc_lines = head[1:] if len(head) > 1 else []
        items.append(
            ProjectItem(
                name=name or None,
                description=" ".join(d for d in desc_lines if not re.match(r"(?i)tech", d)) or None,
                technologies=techs,
                bullets=bullets if head else bullets[1:],
                link=link_m.group(0) if link_m else None,
            )
        )
    return [p for p in items if p.name]


def parse_certifications(lines: list[str]) -> list[CertificationItem]:
    out: list[CertificationItem] = []
    for line in lines:
        s = _strip_bullet(line)
        if not s or len(s) < 4:
            continue
        year_m = _YEAR.search(s)
        s_noyear = _YEAR.sub("", s).strip(" ,|()–-")
        parts = [p.strip() for p in re.split(r"\s+[|–—-]\s+|\s+by\s+|\s*\(\s*|\)", s_noyear) if p.strip()]
        name = parts[0] if parts else s_noyear
        issuer = parts[1] if len(parts) > 1 and len(parts[1]) <= 60 else None
        out.append(CertificationItem(name=name, issuer=issuer, year=int(year_m.group(0)) if year_m else None))
    return out


def parse_skill_list(lines: list[str]) -> list[str]:
    raw: list[str] = []
    for line in lines:
        s = _strip_bullet(line)
        s = re.sub(r"^[A-Za-z &/]{2,40}:\s*", "", s)  # drop "Languages:" style labels
        for tok in re.split(r"\s*[,|;•]\s*|\s{3,}|\s+/\s+", s):
            tok = tok.strip(" .()")
            if tok and len(tok) <= 50 and tok not in raw:
                raw.append(tok)
    return raw


@dataclass
class RuleParse:
    resume: ParsedResume
    confidence: dict[str, float]
    sections: Sections


def parse(text: str) -> RuleParse:
    sec = split_sections(text)
    get = sec.by_name.get
    emails, phones, links = find_emails(text), find_phones(text), find_links(text)
    name = _guess_name(sec.header) if sec.header else _guess_name(text.splitlines()[:4])
    location, loc_conf = _guess_location(sec.header or text.splitlines()[:6])

    resume = ParsedResume(
        full_name=name,
        email=emails[0] if emails else None,
        phone=phones[0] if phones else None,
        location=location,
        links=links,
        summary=" ".join(_strip_bullet(x) for x in get("summary", []) if x.strip()) or None,
        education=parse_education(get("education", [])),
        experience=parse_experience(get("experience", [])),
        projects=parse_projects(get("projects", []), links),
        certifications=parse_certifications(get("certifications", [])),
        achievements=[_strip_bullet(x) for x in get("achievements", []) if _strip_bullet(x)],
        skills=parse_skill_list(get("skills", [])),
    )
    conf = {
        "full_name": 0.6 if name else 0.0,
        "email": 0.99 if emails else 0.0,
        "phone": 0.95 if phones else 0.0,
        "location": loc_conf,
        "links": 0.99 if links else 0.0,
        "summary": 0.8 if resume.summary else 0.0,
        "education": 0.6 if resume.education else 0.0,
        "experience": 0.5 if resume.experience else 0.0,
        "projects": 0.6 if resume.projects else 0.0,
        "certifications": 0.6 if resume.certifications else 0.0,
        "achievements": 0.7 if resume.achievements else 0.0,
        "skills": 0.85 if resume.skills else 0.0,
    }
    return RuleParse(resume, conf, sec)
