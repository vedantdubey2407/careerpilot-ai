"""Normalise provider records into consistent, explainable job fields.

Everything here is deterministic and never invents data: a field we can't read from the posting stays
None or "unknown". Skills are classified by where they appear:
- required: in a requirements/qualifications section, or a line that says must/required
- preferred: in a nice-to-have/bonus/preferred section or line
- mentioned: anywhere else (company blurb, tech stack line)
"""

from __future__ import annotations

import hashlib
import html
import re
from dataclasses import dataclass, field
from datetime import datetime
from html.parser import HTMLParser

from app.integrations.jobs.base import RawJob
from app.models.enums import EmploymentType, ExperienceLevel, SkillImportance, WorkMode
from app.services.skills.taxonomy import get_taxonomy

INDIA_PLACES = {
    "india",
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
    "chandigarh",
    "thiruvananthapuram",
    "trivandrum",
    "bhubaneswar",
    "nagpur",
    "visakhapatnam",
    "lucknow",
    "goa",
    "karnataka",
    "maharashtra",
    "telangana",
    "tamil nadu",
    "kerala",
    "haryana",
    "uttar pradesh",
    "west bengal",
}


# ------------------------------------------------------------------ html -> text
class _TextExtractor(HTMLParser):
    BLOCK = {"p", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6", "section", "tr", "ul", "ol"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:  # noqa: ARG002
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "li":
            self.parts.append("\n• ")
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        elif tag in self.BLOCK or tag == "li":
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(value: str, *, is_html: bool = True) -> str:
    """Plain text with paragraph breaks and • bullets. Output is safe to render as text."""
    if not value:
        return ""
    if is_html and re.search(r"<[a-zA-Z/][^>]*>", value):
        p = _TextExtractor()
        p.feed(value)
        p.close()
        text = "".join(p.parts)
    else:
        text = html.unescape(value)
    text = text.replace("\r", "").replace(" ", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n•\s*\n", "\n• ", text)
    text = re.sub(r"\n{2,}•", "\n•", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ------------------------------------------------------------------ fields
def classify_work_mode(hint: str | None, title: str, location: str | None, text: str) -> WorkMode:
    h = (hint or "").lower()
    if "hybrid" in h:
        return WorkMode.hybrid
    if "remote" in h:
        return WorkMode.remote
    if h in ("on-site", "onsite", "office", "in-office"):
        return WorkMode.onsite
    blob = f"{title} {location or ''}".lower()
    if "hybrid" in blob:
        return WorkMode.hybrid
    if re.search(r"\bremote\b", blob):
        return WorkMode.remote
    body = text.lower()
    if re.search(r"\bhybrid\b", body):
        return WorkMode.hybrid
    if re.search(r"\b(fully remote|100% remote|remote[- ]first|work from anywhere)\b", body):
        return WorkMode.remote
    if re.search(r"\b(on-?site|in[- ]office|work from office)\b", body):
        return WorkMode.onsite
    return WorkMode.unknown


def classify_employment(hint: str | None, title: str) -> EmploymentType:
    blob = f"{hint or ''} {title}".lower()
    if re.search(r"\bintern(ship)?\b|\btrainee\b|\bapprentice", blob):
        return EmploymentType.internship
    if re.search(r"part[ _-]?time|werkstudent|working student", blob):
        return EmploymentType.part_time
    if re.search(r"\bcontract(or)?\b|freelance", blob):
        return EmploymentType.contract
    if re.search(r"temporary|\btemp\b|fixed[- ]term", blob):
        return EmploymentType.temporary
    if re.search(r"full[ _-]?time|permanent|vollzeit", blob):
        return EmploymentType.full_time
    return EmploymentType.unknown


_YEARS = re.compile(
    r"(?P<a>\d{1,2})(?:\s*(?:-|–|to)\s*(?P<b>\d{1,2}))?\s*\+?\s*(?:years?|yrs?)(?:\s+of)?(?:\s+\w+){0,3}?\s+"
    r"(?:experience|exp\b)|(?:experience|exp)[:\s]+(?P<c>\d{1,2})(?:\s*(?:-|–|to)\s*(?P<d>\d{1,2}))?\s*\+?\s*(?:years?|yrs?)",
    re.IGNORECASE,
)


def classify_experience(
    title: str, text: str, employment: EmploymentType
) -> tuple[ExperienceLevel, float | None, float | None]:
    lo = hi = None
    m = _YEARS.search(text)
    if m:
        a, b = (m.group("a"), m.group("b")) if m.group("a") else (m.group("c"), m.group("d"))
        lo = float(a)
        hi = float(b) if b else None
    t = title.lower()
    if employment == EmploymentType.internship or re.search(r"\bintern", t):
        level = ExperienceLevel.internship
    elif re.search(r"\b(principal|staff|lead|head|architect|manager|director)\b", t):
        level = ExperienceLevel.lead
    elif re.search(r"\b(senior|sr\.?)\b", t):
        level = ExperienceLevel.senior
    elif re.search(r"\b(junior|jr\.?|graduate|entry[- ]level|fresher|new grad|associate)\b", t):
        level = ExperienceLevel.entry
    elif lo is not None:
        level = ExperienceLevel.entry if lo <= 2 else ExperienceLevel.mid if lo <= 5 else ExperienceLevel.senior
    elif re.search(r"\b(mid[- ]level|ii|2)\b", t):
        level = ExperienceLevel.mid
    else:
        level = ExperienceLevel.unknown
    return level, lo, hi


_MONEY = re.compile(
    r"(?P<cur>[$€£₹]|usd|eur|gbp|inr|rs\.?)\s*(?P<a>\d[\d,.]*)\s*(?P<ka>k|lpa|l)?\s*(?:-|–|to)\s*"
    r"(?:[$€£₹]|usd|eur|gbp|inr|rs\.?)?\s*(?P<b>\d[\d,.]*)\s*(?P<kb>k|lpa|l)?",
    re.IGNORECASE,
)
_CUR = {
    "$": "USD",
    "usd": "USD",
    "€": "EUR",
    "eur": "EUR",
    "£": "GBP",
    "gbp": "GBP",
    "₹": "INR",
    "inr": "INR",
    "rs": "INR",
    "rs.": "INR",
}


def parse_salary_text(text: str | None) -> tuple[float | None, float | None, str | None, str | None]:
    """'$40,000 - $50,000' -> (40000, 50000, 'USD', 'year'). Returns Nones when not confidently parseable."""
    if not text:
        return None, None, None, None
    m = _MONEY.search(text)
    if not m:
        return None, None, None, None

    def val(x: str, suffix: str | None) -> float:
        n = float(x.replace(",", ""))
        s = (suffix or "").lower()
        if s == "k":
            n *= 1_000
        elif s in ("lpa", "l"):
            n *= 100_000
        return n

    suf = m.group("kb") or m.group("ka")
    a, b = val(m.group("a"), m.group("ka") or suf), val(m.group("b"), suf)
    lo, hi = min(a, b), max(a, b)
    low = text.lower()
    period = (
        "hour"
        if re.search(r"/\s*h(ou)?r|per hour|hourly", low)
        else ("month" if re.search(r"/\s*mo(nth)?|per month|monthly", low) else "year")
    )
    return lo, hi, _CUR.get(m.group("cur").lower().rstrip(".") if m.group("cur") else "", None), period


def detect_country(location: str | None, extra: list[str] | None = None) -> str | None:
    blob = " ".join([location or "", *(extra or [])]).lower()
    if any(re.search(rf"\b{re.escape(p)}\b", blob) for p in INDIA_PLACES):
        return "India"
    return None


# ------------------------------------------------------------------ skills
_REQ_HEAD = re.compile(
    r"\b(requirements?|qualifications?|must[- ]haves?|what you(?:'|’)ll need|what we(?:'|’)re looking for|"
    r"you have|you bring|skills|minimum|basic qualifications|who you are|your profile)\b",
    re.IGNORECASE,
)
_PREF_HEAD = re.compile(
    r"\b(nice[- ]to[- ]haves?|preferred|bonus|good to have|plus(?:es)?|desirable|extra credit|"
    r"preferred qualifications|it(?:'|’)s a plus)\b",
    re.IGNORECASE,
)
_NON_REQ_HEAD = re.compile(
    r"\b(about (?:us|the company|the team|the role)|benefits|perks|what we offer|why join|our stack|"
    r"responsibilities|what you(?:'|’)ll do|the role)\b",
    re.IGNORECASE,
)
_RANK = {SkillImportance.required: 3, SkillImportance.preferred: 2, SkillImportance.mentioned: 1}


def extract_skills(text: str) -> dict[str, SkillImportance]:
    tax = get_taxonomy()
    found: dict[str, SkillImportance] = {}
    section: SkillImportance = SkillImportance.mentioned
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        is_heading = not line.startswith("•") and len(line) <= 60 and not line.endswith(".")
        if is_heading and _PREF_HEAD.search(line):
            section = SkillImportance.preferred
            continue
        if is_heading and _REQ_HEAD.search(line):
            section = SkillImportance.required
            continue
        if is_heading and _NON_REQ_HEAD.search(line):
            section = SkillImportance.mentioned
            continue
        imp = section
        if _PREF_HEAD.search(line):
            imp = SkillImportance.preferred
        elif re.search(r"\b(must|required|mandatory|strong (?:knowledge|experience|proficiency))\b", line, re.I):
            imp = SkillImportance.required
        for m in tax.find(line, skills_section=line.lower().startswith(("skills", "tech stack", "languages"))):
            prev = found.get(m.name)
            if prev is None or _RANK[imp] > _RANK[prev]:
                found[m.name] = imp
    return found


# ------------------------------------------------------------------ identity
def _norm(s: str) -> str:
    s = s.lower()
    s = re.sub(r"\((?:m|f|w|d|x|all genders?|gn)[/|,\s]*(?:m|f|w|d|x)?[/|,\s]*(?:m|f|w|d|x)?\)", " ", s)
    s = re.sub(r"\b(inc|ltd|llc|gmbh|pvt|private|limited|corp|co)\b\.?", " ", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def dedupe_hash(company: str, title: str, location: str | None) -> str:
    city = _norm((location or "").split(",")[0]) or "any"
    return hashlib.sha256(f"{_norm(company)}|{_norm(title)}|{city}".encode()).hexdigest()


def content_hash(*parts: str | None) -> str:
    return hashlib.sha256("\x1f".join(p or "" for p in parts).encode()).hexdigest()


@dataclass
class NormalizedJob:
    source: str
    external_id: str
    title: str
    company: str
    url: str
    description: str
    location: str | None
    country: str | None
    work_mode: WorkMode
    employment_type: EmploymentType
    experience_level: ExperienceLevel
    min_years: float | None
    max_years: float | None
    salary_min: float | None
    salary_max: float | None
    salary_currency: str | None
    salary_period: str | None
    salary_is_estimated: bool
    category: str | None
    posted_at: datetime | None
    dedupe_hash: str
    content_hash: str
    skills: dict[str, SkillImportance] = field(default_factory=dict)
    raw: dict = field(default_factory=dict)


def normalize(r: RawJob) -> NormalizedJob:
    title = re.sub(r"\s+", " ", r.title).strip()[:300]
    company = re.sub(r"\s+", " ", r.company).strip()[:200]
    text = html_to_text(r.description, is_html=r.description_is_html)
    emp = classify_employment(r.employment_hint, title)
    level, lo, hi = classify_experience(title, text, emp)
    smin, smax, scur, sper = r.salary_min, r.salary_max, r.salary_currency, r.salary_period
    if smin is None and smax is None and r.salary_text:
        smin, smax, scur, sper = parse_salary_text(r.salary_text)
    skills = extract_skills(text)
    for t in r.tags:  # provider tags are explicit skill labels when they match the taxonomy
        canon = get_taxonomy().normalize(t)
        if canon and canon not in skills:
            skills[canon] = SkillImportance.mentioned
    raw = dict(r.raw)
    if r.description_is_snippet:
        raw["description_is_snippet"] = True
    if r.salary_text:
        raw["salary_text"] = r.salary_text
    return NormalizedJob(
        source=r.source,
        external_id=r.external_id[:200],
        title=title,
        company=company,
        url=r.url[:1000],
        description=text,
        location=(r.location or None) and r.location.strip()[:300],
        country=detect_country(r.location, (r.raw.get("allLocations") or []) if isinstance(r.raw, dict) else []),
        work_mode=classify_work_mode(r.work_mode_hint, title, r.location, text),
        employment_type=emp,
        experience_level=level,
        min_years=lo,
        max_years=hi,
        salary_min=float(smin) if smin is not None else None,
        salary_max=float(smax) if smax is not None else None,
        salary_currency=scur,
        salary_period=sper,
        salary_is_estimated=r.salary_is_estimated,
        category=(r.category or None) and r.category[:120],
        posted_at=r.posted_at,
        dedupe_hash=dedupe_hash(company, title, r.location),
        content_hash=content_hash(title, company, r.location, text),
        skills=skills,
        raw=raw,
    )
