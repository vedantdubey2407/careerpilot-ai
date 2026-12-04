"""Turn a natural-language job request into structured search criteria (deterministic).

"Find entry-level Python backend internships in Bangalore or remote India requiring FastAPI and SQL"
→ text "python backend", employment internship, level entry, locations [Bengaluru, India], remote_ok,
  required skills [FastAPI, SQL] (+ python as a skill), plus a readable interpretation the UI shows as
  removable chips.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from app.models.enums import EmploymentType, ExperienceLevel, WorkMode
from app.services.skills.taxonomy import get_taxonomy

CITY_CANON = {
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "pune": "Pune",
    "hyderabad": "Hyderabad",
    "chennai": "Chennai",
    "madras": "Chennai",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "ncr": "Delhi NCR",
    "delhi ncr": "Delhi NCR",
    "noida": "Noida",
    "gurgaon": "Gurugram",
    "gurugram": "Gurugram",
    "kolkata": "Kolkata",
    "ahmedabad": "Ahmedabad",
    "kochi": "Kochi",
    "jaipur": "Jaipur",
    "coimbatore": "Coimbatore",
    "mysore": "Mysuru",
    "mysuru": "Mysuru",
    "chandigarh": "Chandigarh",
    "india": "India",
    "london": "London",
    "berlin": "Berlin",
    "singapore": "Singapore",
    "dubai": "Dubai",
    "germany": "Germany",
    "europe": "Europe",
    "usa": "United States",
    "united states": "United States",
    "uk": "United Kingdom",
}
LOCATION_SYNONYMS = {
    "Bengaluru": ["bengaluru", "bangalore"],
    "Mumbai": ["mumbai", "bombay"],
    "Chennai": ["chennai", "madras"],
    "Gurugram": ["gurugram", "gurgaon"],
    "Mysuru": ["mysuru", "mysore"],
    "Delhi": ["delhi", "new delhi"],
    "Delhi NCR": ["delhi", "noida", "gurugram", "gurgaon", "ncr"],
}
_STOP = {
    "find",
    "show",
    "me",
    "list",
    "search",
    "for",
    "jobs",
    "job",
    "roles",
    "role",
    "positions",
    "position",
    "openings",
    "opening",
    "vacancies",
    "in",
    "at",
    "or",
    "and",
    "with",
    "requiring",
    "require",
    "requires",
    "needing",
    "using",
    "that",
    "who",
    "a",
    "an",
    "the",
    "of",
    "to",
    "based",
    "near",
    "around",
    "any",
    "some",
    "level",
    "posted",
    "within",
    "last",
    "past",
    "days",
    "day",
    "week",
    "weeks",
    "month",
    "please",
    "i",
    "want",
    "looking",
    "opportunities",
    "opportunity",
    "work",
    "working",
    "from",
    "skills",
    "skill",
    "experience",
}


class SearchCriteria(BaseModel):
    text: str = Field("", description="free-text part used for keyword and semantic matching")
    skills: list[str] = Field(default_factory=list, description="canonical skill names the job must mention")
    locations: list[str] = Field(default_factory=list)
    remote_ok: bool = False  # with locations: also include remote jobs open to those regions
    work_modes: list[WorkMode] = Field(default_factory=list)
    employment_types: list[EmploymentType] = Field(default_factory=list)
    experience_levels: list[ExperienceLevel] = Field(default_factory=list)
    companies: list[str] = Field(default_factory=list)
    posted_within_days: int | None = Field(None, ge=1, le=365)
    salary_min: float | None = Field(None, ge=0)


class ParsedQuery(BaseModel):
    criteria: SearchCriteria
    interpretation: list[str]


def parse_query(q: str) -> ParsedQuery:
    original = q.strip()
    low = f" {original.lower()} "
    used: list[tuple[int, int]] = []
    notes: list[str] = []
    c = SearchCriteria()

    def mark(m: re.Match[str]) -> None:
        used.append(m.span())

    # Employment and level
    for pat, et in [
        (r"\bintern(ship)?s?\b", EmploymentType.internship),
        (r"\bfull[- ]?time\b", EmploymentType.full_time),
        (r"\bpart[- ]?time\b", EmploymentType.part_time),
        (r"\bcontract(ual)?\b|\bfreelance\b", EmploymentType.contract),
    ]:
        for m in re.finditer(pat, low):
            mark(m)
            if et not in c.employment_types:
                c.employment_types.append(et)
    for pat, lv in [
        (r"\b(entry[- ]level|fresher|freshers|junior|graduate|new grad|0-?[12] ?y(ea)?rs?)\b", ExperienceLevel.entry),
        (r"\bmid[- ]level\b", ExperienceLevel.mid),
        (r"\b(senior|sr\.?)\b", ExperienceLevel.senior),
        (r"\b(lead|staff|principal)\b", ExperienceLevel.lead),
    ]:
        for m in re.finditer(pat, low):
            mark(m)
            if lv not in c.experience_levels:
                c.experience_levels.append(lv)
    if EmploymentType.internship in c.employment_types and ExperienceLevel.entry in c.experience_levels:
        c.experience_levels.append(ExperienceLevel.internship)

    # Work mode and places
    remote = bool(re.search(r"\b(remote|work from home|wfh)\b", low))
    for m in re.finditer(r"\b(remote|work from home|wfh)\b", low):
        mark(m)
    for m in re.finditer(r"\bhybrid\b", low):
        mark(m)
        c.work_modes.append(WorkMode.hybrid)
    for m in re.finditer(r"\b(on-?site|in[- ]office)\b", low):
        mark(m)
        c.work_modes.append(WorkMode.onsite)
    for key in sorted(CITY_CANON, key=len, reverse=True):
        for m in re.finditer(rf"\b{re.escape(key)}\b", low):
            if any(s < m.end() and m.start() < e for s, e in used):
                continue
            mark(m)
            name = CITY_CANON[key]
            if name not in c.locations:
                c.locations.append(name)
    if remote and c.locations:
        c.remote_ok = True
        notes.append(f"In {' or '.join(c.locations)}, or remote roles open there")
    elif remote:
        c.work_modes.append(WorkMode.remote)
    elif c.locations:
        notes.append(f"In {', '.join(c.locations)}")

    # Recency
    for pat, days in [
        (r"\b(today|last 24 hours|past day)\b", 1),
        (r"\b(this|last|past) week\b|\blast 7 days\b", 7),
        (r"\b(this|last|past) month\b|\blast 30 days\b", 30),
    ]:
        rm = re.search(pat, low)
        if rm:
            mark(rm)
            c.posted_within_days = days
            notes.append(f"Posted in the last {days} day{'s' if days > 1 else ''}")
            break

    # Skills: after "requiring/with/using/knowing" they're requirements; elsewhere they're search terms.
    tax = get_taxonomy()
    req_zone = re.search(r"\b(requiring|require[sd]?|with|using|knowing|that need|needing)\b(.*)$", low)
    zone_start = req_zone.start() if req_zone else len(low)
    for sm in tax.find(low):
        if any(s < sm.end and sm.start < e for s, e in used):
            continue
        if sm.start >= zone_start and sm.name not in c.skills:
            c.skills.append(sm.name)
            used.append((sm.start, sm.end))
    if c.skills:
        notes.append("Must mention " + ", ".join(tax.display(s) for s in c.skills))

    # Remaining words become the free-text query.
    keep = "".join(ch if not any(s <= i < e for s, e in used) else " " for i, ch in enumerate(low))
    words = [w for w in re.findall(r"[a-z0-9+#./-]+", keep) if w not in _STOP and len(w) > 1]
    c.text = " ".join(words)
    if c.employment_types:
        notes.append(" or ".join(e.value.replace("_", "-") for e in c.employment_types).capitalize())
    if c.experience_levels:
        notes.append(
            " or ".join(v.value for v in c.experience_levels if v != ExperienceLevel.internship).capitalize() + " level"
            if any(v != ExperienceLevel.internship for v in c.experience_levels)
            else "Internship level"
        )
    for wm, label in ((WorkMode.remote, "Remote"), (WorkMode.hybrid, "Hybrid"), (WorkMode.onsite, "On-site")):
        if wm in c.work_modes:
            notes.append(label)
    if c.text:
        notes.insert(0, f"Matching “{c.text}”")
    return ParsedQuery(criteria=c, interpretation=notes)
