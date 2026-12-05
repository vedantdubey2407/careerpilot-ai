"""Deterministic, explainable job–candidate match scoring.

MATCH = w_skills*SKILLS + w_exp*EXPERIENCE + w_sem*SEMANTIC + w_loc*LOCATION + w_pref*PREFERENCE

Every component is 0–100. Weights come from settings (default 0.30/0.25/0.20/0.15/0.10). A component
that can't be computed (no embedding, or a posting with no recognisable skills) is marked unavailable
and its weight is redistributed over the others, so a missing signal is never scored as a zero.
The full breakdown (inputs, sub-scores, weights, contributions) is returned so the number can be
audited. These are pure functions over plain data, so the evaluation harness runs them without a DB.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.models.enums import EmploymentType, ExperienceLevel, SkillImportance, SkillLevel, WorkMode

SCORING_VERSION = "match-v2"
NO_SKILLS_SCORE = 30.0

IMPORTANCE_WEIGHT = {SkillImportance.required: 1.0, SkillImportance.preferred: 0.5, SkillImportance.mentioned: 0.2}
LEVEL_ORDINAL = {
    ExperienceLevel.internship: 0,
    ExperienceLevel.entry: 1,
    ExperienceLevel.mid: 2,
    ExperienceLevel.senior: 3,
    ExperienceLevel.lead: 4,
}
LOCATION_SYNONYMS = {
    "bengaluru": {"bengaluru", "bangalore"},
    "mumbai": {"mumbai", "bombay"},
    "chennai": {"chennai", "madras"},
    "gurugram": {"gurugram", "gurgaon"},
    "mysuru": {"mysuru", "mysore"},
    "delhi": {"delhi", "new delhi", "ncr"},
    "delhi ncr": {"delhi", "noida", "gurugram", "gurgaon", "ncr"},
}
_OPEN_REMOTE = ("worldwide", "anywhere", "global")
# Countries and regions that, named in a remote posting's location, restrict who can apply.
_PLACE_NAMES = re.compile(
    r"\b(us|usa|u\.s\.|united states|america|americas|north america|latam|latin america|canada|mexico|"
    r"brazil|argentina|colombia|chile|peru|uk|u\.k\.|united kingdom|england|scotland|ireland|europe|eu|emea|"
    r"germany|france|spain|portugal|italy|netherlands|belgium|poland|romania|serbia|czech|austria|"
    r"switzerland|sweden|norway|denmark|finland|estonia|ukraine|turkey|israel|uae|dubai|saudi|egypt|"
    r"nigeria|kenya|south africa|japan|korea|china|taiwan|hong kong|singapore|malaysia|indonesia|"
    r"philippines|vietnam|thailand|australia|new zealand|anz|"
    r"california|new york|texas|washington|seattle|san francisco|chicago|boston|austin|toronto|"
    r"vancouver|london|berlin|amsterdam|paris|dublin|madrid|lisbon|warsaw|tokyo|sydney|sao paulo)\b",
    re.I,
)
_REGION_TERMS = {"india": ("india", "asia", "apac")}
_ROLE_STOP = {
    "engineer",
    "developer",
    "intern",
    "senior",
    "junior",
    "sr",
    "jr",
    "lead",
    "the",
    "and",
    "of",
    "-",
    "i",
    "ii",
}


# ---------------------------------------------------------------- inputs
@dataclass
class CandidateSkillIn:
    name: str
    display: str
    level: SkillLevel = SkillLevel.not_assessed
    demonstrated: bool = False  # evidence in projects or experience, not just a skills list
    source: str = "resume"


@dataclass
class CandidateFeatures:
    skills: dict[str, CandidateSkillIn]
    effective_years: float | None  # None = no dated roles at all
    internship_months: int = 0
    job_months: int = 0
    project_count: int = 0
    declared_level: ExperienceLevel = ExperienceLevel.unknown
    is_student: bool = False  # graduation year in the future
    degrees: list[str] = field(default_factory=list)  # lower-cased degree strings
    location: str | None = None
    country: str | None = None
    preferred_locations: list[str] = field(default_factory=list)
    work_modes: list[str] = field(default_factory=list)
    employment_types: list[str] = field(default_factory=list)
    target_roles: list[str] = field(default_factory=list)


@dataclass
class JobSkillIn:
    name: str
    display: str
    importance: SkillImportance


@dataclass
class JobFeatures:
    title: str
    company: str
    location: str | None
    country: str | None
    work_mode: WorkMode
    employment_type: EmploymentType
    experience_level: ExperienceLevel
    min_years: float | None
    max_years: float | None
    skills: list[JobSkillIn]
    description: str = ""


@dataclass
class FeedbackSignal:
    """Similarity of this job to jobs the user liked / rejected, and company-level signals."""

    liked_similarity: float | None = None
    disliked_similarity: float | None = None
    liked_count: int = 0
    disliked_count: int = 0
    company_dismissed: bool = False
    company_liked: bool = False


@dataclass
class Weights:
    skills: float = 0.30
    experience: float = 0.25
    semantic: float = 0.20
    location: float = 0.15
    preference: float = 0.10

    def as_dict(self) -> dict[str, float]:
        return dict(self.__dict__)


@dataclass
class Caps:
    abroad: float = 45.0  # job abroad (or remote restricted to another region) not in your preferences
    level_gap: float = 55.0  # role two or more levels above yours


@dataclass
class Component:
    score: float | None  # 0–100, None = unavailable
    details: dict
    positives: list[str] = field(default_factory=list)
    concerns: list[str] = field(default_factory=list)


@dataclass
class MatchResult:
    score: float
    weighted_score: float
    caps: list[dict]
    components: dict[str, Component]
    weights: dict[str, float]
    effective_weights: dict[str, float]
    contributions: dict[str, float]
    positives: list[str]
    concerns: list[str]
    summary: str
    skills_matched: list[str]
    skills_missing_required: list[str]
    skills_missing_preferred: list[str]

    def breakdown(self) -> dict:
        return {
            "components": {
                k: {
                    "score": None if c.score is None else round(c.score, 1),
                    "weight": self.weights[k],
                    "effective_weight": round(self.effective_weights[k], 4),
                    "contribution": round(self.contributions[k], 2),
                    "details": c.details,
                }
                for k, c in self.components.items()
            },
            "weighted_score": self.weighted_score,
            "caps": self.caps,
            "formula": "min(sum(effective_weight * component_score), applicable caps); "
            "unavailable components' weight is redistributed",
            "scoring_version": SCORING_VERSION,
        }

    def explanation(self) -> dict:
        return {
            "summary": self.summary,
            "positives": self.positives,
            "concerns": self.concerns,
            "skills_matched": self.skills_matched,
            "skills_missing_required": self.skills_missing_required,
            "skills_missing_preferred": self.skills_missing_preferred,
        }


def _clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, v))


# ---------------------------------------------------------------- skills
def _strength(cs: CandidateSkillIn) -> tuple[float, str]:
    if cs.level == SkillLevel.strong:
        return 1.0, "strong"
    if cs.level == SkillLevel.intermediate:
        return 0.85, "intermediate"
    if cs.level == SkillLevel.needs_improvement:
        return 0.5, "needs improvement"
    if cs.demonstrated:
        return 1.0, "used in a project or role"
    if cs.source == "user":
        return 0.85, "added by you"
    return 0.75, "listed only"


def score_skills(c: CandidateFeatures, j: JobFeatures) -> tuple[Component, list[str], list[str], list[str]]:
    if not j.skills:
        if len(c.skills) >= 3:
            # Technical postings almost always name tools; one that names none is usually a non-technical role.
            return (
                Component(
                    NO_SKILLS_SCORE,
                    {"note": "The posting names none of the skills we track; scored as weak evidence of fit."},
                    concerns=["The posting doesn't name any of the skills we track (often a non-technical role)."],
                ),
                [],
                [],
                [],
            )
        return (
            Component(
                None,
                {"reason": "The posting lists no skills we recognise, and your profile has too few to judge."},
                concerns=["The posting doesn't list recognisable skills, so skill fit couldn't be scored."],
            ),
            [],
            [],
            [],
        )
    total = earned = 0.0
    rows = []
    matched, miss_req, miss_pref = [], [], []
    req_total = req_hit = 0
    for s in j.skills:
        w = IMPORTANCE_WEIGHT[s.importance]
        total += w
        cs = c.skills.get(s.name)
        if s.importance == SkillImportance.required:
            req_total += 1
        if cs:
            st, why = _strength(cs)
            earned += w * st
            matched.append(s.display)
            if s.importance == SkillImportance.required:
                req_hit += 1
            rows.append(
                {"skill": s.display, "importance": s.importance.value, "weight": w, "strength": st, "basis": why}
            )
        else:
            rows.append(
                {
                    "skill": s.display,
                    "importance": s.importance.value,
                    "weight": w,
                    "strength": 0.0,
                    "basis": "not in profile",
                }
            )
            if s.importance == SkillImportance.required:
                miss_req.append(s.display)
            elif s.importance == SkillImportance.preferred:
                miss_pref.append(s.display)
    score = 100 * earned / total
    comp = Component(
        score,
        {
            "required_matched": req_hit,
            "required_total": req_total,
            "importance_weights": {k.value: v for k, v in IMPORTANCE_WEIGHT.items()},
            "skills": rows,
        },
    )
    demonstrated = [str(r["skill"]) for r in rows if r["basis"] == "used in a project or role"]
    if req_total and req_hit == req_total:
        comp.positives.append(f"You have all {req_total} required skills.")
    elif req_hit:
        comp.positives.append(f"You have {req_hit} of {req_total} required skills.")
    if demonstrated:
        comp.positives.append(f"Shown in your projects or roles: {', '.join(demonstrated[:4])}.")
    if miss_req:
        comp.concerns.append(f"Required skills not in your profile: {', '.join(miss_req[:5])}.")
    return comp, matched, miss_req, miss_pref


# ---------------------------------------------------------------- experience
def candidate_level(c: CandidateFeatures) -> tuple[ExperienceLevel, str]:
    if c.declared_level != ExperienceLevel.unknown:
        return c.declared_level, "your stated level"
    y = c.effective_years
    if y is None or y < 1:
        return (ExperienceLevel.internship if c.is_student else ExperienceLevel.entry), "from your resume"
    if y < 3:
        return ExperienceLevel.entry, "from your resume"
    if y < 6:
        return ExperienceLevel.mid, "from your resume"
    return ExperienceLevel.senior, "from your resume"


_PHD = re.compile(r"\bph\.?\s?d\b[^.]{0,40}\b(required|must)\b|\b(required|must have)[^.]{0,30}\bph\.?\s?d\b", re.I)


def score_experience(c: CandidateFeatures, j: JobFeatures) -> Component:
    lvl, lvl_src = candidate_level(c)
    years = c.effective_years or 0.0
    details: dict = {
        "candidate_level": lvl.value,
        "candidate_level_source": lvl_src,
        "candidate_effective_years": years,
        "job_level": j.experience_level.value,
        "job_min_years": j.min_years,
    }
    pos: list[str] = []
    con: list[str] = []
    parts: list[float] = []

    # Level fit. Internships are a special case: they target students and fresh graduates.
    if j.experience_level == ExperienceLevel.internship or j.employment_type == EmploymentType.internship:
        if lvl in (ExperienceLevel.internship, ExperienceLevel.entry):
            parts.append(100)
            pos.append(
                "Internship that fits your stage." if c.is_student else "Internship open to early-career candidates."
            )
        else:
            parts.append(55)
            con.append("Internships usually target students; you may be overqualified.")
        details["level_fit"] = parts[-1]
    elif j.experience_level != ExperienceLevel.unknown and lvl != ExperienceLevel.unknown:
        gap = LEVEL_ORDINAL[j.experience_level] - LEVEL_ORDINAL[lvl]
        if lvl == ExperienceLevel.internship:
            gap -= 1  # a final-year student is effectively entry level for graduate roles
        fit = {-3: 60, -2: 75, -1: 95, 0: 100, 1: 65, 2: 35}.get(max(-3, min(gap, 3)), 15)
        parts.append(fit)
        details["level_fit"] = fit
        details["level_gap"] = gap
        if gap >= 2:
            con.append(f"The role is {j.experience_level.value}-level; you're closer to {lvl.value}.")
        elif gap == 1:
            con.append(f"The role is a step above your current level ({j.experience_level.value}).")
        elif gap <= -2:
            con.append("You may be more experienced than this role needs.")
        else:
            pos.append(f"Seniority fits ({j.experience_level.value}).")
    else:
        details["level_fit"] = None

    # Years. Shortfalls reduce the score but never to zero: postings often over-ask, and projects count.
    if j.min_years is not None and j.min_years > 0:
        short = j.min_years - years
        if short <= 0:
            yf = 100.0
            pos.append(f"You meet the {j.min_years:g}+ years asked for.")
        else:
            yf = max(20.0, 100 - 25 * short)
            if c.project_count >= 2 and short <= 2:
                yf = min(100.0, yf + 10)
                details["project_credit"] = 10
                pos.append(f"{c.project_count} projects partly offset the experience gap.")
            con.append(f"Asks for {j.min_years:g}+ years; your resume shows about {years:g}.")
        parts.append(yf)
        details["years_fit"] = yf
    elif j.min_years == 0:
        parts.append(100)
        details["years_fit"] = 100
        pos.append("No prior experience required.")

    # Education: only a hard PhD requirement is checked; degree wording elsewhere is too noisy to score.
    if _PHD.search(j.description or ""):
        has_phd = any("phd" in d.replace(".", "").replace(" ", "") or "doctor" in d for d in c.degrees)
        details["phd_required"] = True
        if not has_phd:
            parts.append(30)
            con.append("The posting requires a PhD.")

    if not parts:
        details["note"] = "The posting doesn't state a level or years of experience."
        return Component(70, details, pos, ["The posting doesn't state the experience it needs."])
    return Component(sum(parts) / len(parts), details, pos, con)


# ---------------------------------------------------------------- semantic
def score_semantic(similarity: float | None, floor: float, ceil: float, lexical: bool) -> Component:
    if similarity is None:
        return Component(None, {"reason": "No profile or job embedding available."})
    s = _clamp(100 * (similarity - floor) / (ceil - floor))
    details = {"cosine_similarity": round(similarity, 4), "mapped_from": [floor, ceil], "lexical_fallback": lexical}
    comp = Component(s, details)
    if lexical:
        details["note"] = "Lexical fallback embedder: measures word overlap, not meaning."
    if s >= 70:
        comp.positives.append("Your profile reads closely like this posting.")
    return comp


# ---------------------------------------------------------------- location
def _places(text: str) -> set[str]:
    """All names for a place: "Bangalore" and "Bengaluru" match each other in either direction."""
    t = text.lower().strip()
    out = {t}
    for key, names in LOCATION_SYNONYMS.items():
        if t == key or t in names:
            out |= names | {key}
    return out


def _loc_match(prefs: list[str], location: str | None) -> str | None:
    if not location:
        return None
    loc = location.lower()
    for p in prefs:
        if any(term in loc for term in _places(p)):
            return p
    return None


def score_location(c: CandidateFeatures, j: JobFeatures) -> Component:
    modes = {m.lower() for m in c.work_modes}
    prefs = [p for p in c.preferred_locations if p.lower() != "remote"] or ([c.location] if c.location else [])
    wants_remote = "remote" in modes or any(p.lower() == "remote" for p in c.preferred_locations)
    country = (c.country or "").lower()
    details: dict = {"job_location": j.location, "job_work_mode": j.work_mode.value, "your_work_modes": sorted(modes)}
    if not modes and not prefs:
        return Component(
            60,
            {**details, "note": "No location or work-mode preference set."},
            concerns=["Set location preferences for a better location match."],
        )
    loc = (j.location or "").lower()
    if j.work_mode == WorkMode.remote:
        open_world = not loc or any(t in loc for t in _OPEN_REMOTE) or loc.strip() == "remote"
        in_region = bool(country) and (country in loc or any(t in loc for t in _REGION_TERMS.get(country, ())))
        # Checked before the work-mode preference, so a remote job limited to another country is always
        # flagged (and capped), whether or not you chose remote work.
        if country and not open_world and not in_region and _PLACE_NAMES.search(loc):
            details["outside_your_country"] = True
            return Component(
                30 if modes and not wants_remote else 35, details, concerns=[f"Remote only within {j.location}."]
            )
        if modes and not wants_remote:
            return Component(40, details, concerns=["Remote role, but you didn't choose remote work."])
        if open_world or in_region:
            return Component(100, details, positives=["Remote role open to your location."])
        return Component(70, details, concerns=[f"Remote, but listed as {j.location}; check eligibility."])
    hit = _loc_match(prefs, j.location)
    mode_ok = not modes or j.work_mode.value in modes or j.work_mode == WorkMode.unknown
    if hit:
        score, pos, con = 100.0, [f"In {hit}, one of your preferred locations."], []
    elif country and country in loc or (country and (j.country or "").lower() == country):
        score, pos, con = 65.0, [], [f"{j.location} isn't one of your preferred cities (same country)."]
    else:
        score, pos, con = 20.0, [], [f"Based in {j.location or 'an unstated location'}; would need relocation."]
        if country and j.location and (j.country or "").lower() != country:
            details["outside_your_country"] = True
    if not mode_ok:
        score = min(score, 30.0)
        con.append(f"{j.work_mode.value.capitalize()} role; you prefer {', '.join(sorted(modes))}.")
    details["matched_preference"] = hit
    return Component(score, details, pos, con)


# ---------------------------------------------------------------- preference
def _role_tokens(t: str) -> set[str]:
    words = re.findall(r"[a-z0-9+#.]+", t.lower())
    alias = {"ml": "machine learning", "ai": "ai", "sde": "software", "swe": "software"}
    out: set[str] = set()
    for w in words:
        w = alias.get(w, w)
        out.update(x for x in w.split() if x not in _ROLE_STOP)
    return out


def role_fit(targets: list[str], title: str) -> tuple[float | None, str | None]:
    if not targets:
        return None, None
    tt = _role_tokens(title)
    best, which = 0.0, None
    for r in targets:
        rt = _role_tokens(r)
        if not rt:
            continue
        overlap = len(rt & tt) / len(rt)
        if overlap > best:
            best, which = overlap, r
    return best, which


def score_preference(c: CandidateFeatures, j: JobFeatures, fb: FeedbackSignal | None) -> Component:
    parts: dict[str, float] = {}
    pos: list[str] = []
    con: list[str] = []
    # Employment type
    if c.employment_types:
        if j.employment_type == EmploymentType.unknown:
            parts["employment_type"] = 70
        elif j.employment_type.value in c.employment_types:
            parts["employment_type"] = 100
            pos.append(f"{j.employment_type.value.replace('_', '-').capitalize()}, as you prefer.")
        else:
            parts["employment_type"] = 20
            con.append(f"It's {j.employment_type.value.replace('_', '-')}, not a type you chose.")
    # Target role
    fit, which = role_fit(c.target_roles, j.title)
    if fit is not None:
        parts["target_role"] = round(25 + 75 * fit, 1)
        if fit >= 0.99:
            pos.append(f"Matches your target role ({which}).")
        elif fit >= 0.5:
            pos.append(f"Close to your target role ({which}).")
        else:
            con.append("Not one of your target roles.")
    base = sum(parts.values()) / len(parts) if parts else 60.0
    details: dict = {"parts": parts, "base": round(base, 1)}
    if not parts:
        details["note"] = "No role or job-type preferences set."
    # Feedback: nudge toward what the user saved/applied to, away from what they dismissed.
    adj = 0.0
    if fb:
        if fb.liked_similarity is not None:
            adj += 30 * max(0.0, fb.liked_similarity - 0.3)
        if fb.disliked_similarity is not None:
            adj -= 30 * max(0.0, fb.disliked_similarity - 0.3)
        if fb.company_dismissed:
            adj -= 10
            con.append(f"You've dismissed other roles at {j.company}.")
        if fb.company_liked:
            adj += 5
        adj = max(-25.0, min(15.0, adj))
        details["feedback"] = {
            "liked_similarity": None if fb.liked_similarity is None else round(fb.liked_similarity, 3),
            "disliked_similarity": None if fb.disliked_similarity is None else round(fb.disliked_similarity, 3),
            "liked_count": fb.liked_count,
            "disliked_count": fb.disliked_count,
            "company_dismissed": fb.company_dismissed,
            "adjustment": round(adj, 1),
        }
        if adj >= 5:
            pos.append("Similar to jobs you saved or applied to.")
        elif adj <= -5 and not fb.company_dismissed:
            con.append("Similar to jobs you dismissed.")
    return Component(_clamp(base + adj), details, pos, con)


# ---------------------------------------------------------------- combine
_LABEL = {
    "skills": "skills",
    "experience": "experience",
    "semantic": "semantic fit",
    "location": "location",
    "preference": "preferences",
}


def _summary(score: float, comps: dict[str, Component], matched: list[str], miss_req: list[str]) -> str:
    band = "Strong" if score >= 75 else "Good" if score >= 60 else "Partial" if score >= 45 else "Weak"
    scored = {k: v.score for k, v in comps.items() if v.score is not None}
    best = max(scored, key=lambda k: scored[k]) if scored else None
    worst = min(scored, key=lambda k: scored[k]) if scored else None
    s = f"{band} match ({score:.0f}/100)."
    if matched:
        s += f" You have {len(matched)} of the skills it lists."
    if miss_req:
        s += f" Missing required: {', '.join(miss_req[:3])}."
    if best and worst and best != worst and scored[best] > scored[worst]:
        s += f" Strongest on {_LABEL[best]}, weakest on {_LABEL[worst]}."
    return s


def match(
    c: CandidateFeatures,
    j: JobFeatures,
    *,
    similarity: float | None,
    weights: Weights,
    feedback: FeedbackSignal | None = None,
    semantic_floor: float = 0.10,
    semantic_ceil: float = 0.60,
    lexical: bool = False,
    caps: Caps | None = None,
) -> MatchResult:
    caps = caps or Caps()
    skills, matched, miss_req, miss_pref = score_skills(c, j)
    comps = {
        "skills": skills,
        "experience": score_experience(c, j),
        "semantic": score_semantic(similarity, semantic_floor, semantic_ceil, lexical),
        "location": score_location(c, j),
        "preference": score_preference(c, j, feedback),
    }
    w = weights.as_dict()
    avail = {k: w[k] for k, comp in comps.items() if comp.score is not None}
    norm = sum(avail.values()) or 1.0
    eff = {k: (avail[k] / norm if k in avail else 0.0) for k in comps}
    contrib = {k: eff[k] * (comps[k].score or 0.0) for k in comps}
    weighted = round(sum(contrib.values()), 1)
    positives = [p for comp in comps.values() for p in comp.positives]
    concerns = [p for comp in comps.values() for p in comp.concerns]

    # Eligibility caps: a job you realistically can't take shouldn't outrank ones you can, however well
    # the other parts score. Each applied cap is recorded in the breakdown and named in the concerns.
    applied: list[dict] = []
    if comps["location"].details.get("outside_your_country"):
        applied.append(
            {
                "rule": "outside_your_country",
                "cap": caps.abroad,
                "reason": "The job is in another country and isn't in your preferred locations.",
            }
        )
    gap = comps["experience"].details.get("level_gap")
    if isinstance(gap, int) and gap >= 2:
        applied.append(
            {"rule": "seniority_gap", "cap": caps.level_gap, "reason": f"The role is {gap} levels above yours."}
        )
    score = weighted
    for cap in applied:
        if score > cap["cap"]:
            score = float(cap["cap"])
            cap["applied"] = True
        else:
            cap["applied"] = False
    for cap in applied:
        if cap["applied"]:
            concerns.insert(0, f"Score capped at {cap['cap']:g}: {cap['reason']}")
    return MatchResult(
        score=score,
        weighted_score=weighted,
        caps=applied,
        components=comps,
        weights=w,
        effective_weights=eff,
        contributions=contrib,
        positives=positives,
        concerns=concerns,
        summary=_summary(score, comps, matched, miss_req),
        skills_matched=matched,
        skills_missing_required=miss_req,
        skills_missing_preferred=miss_pref,
    )
