"""Deterministic, explainable resume quality analysis.

This is CareerPilot's own transparent rubric. It does not reproduce any proprietary applicant
tracking system (ATS) scoring. Every category reports its score, weight, the checks it ran and
the evidence behind each finding, so the user can see why a score is what it is.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Literal

from pydantic import BaseModel

from app.services.resume.schemas import ParseResult
from app.services.skills.taxonomy import get_taxonomy

RUBRIC_VERSION = "2026.12-1"

Severity = Literal["good", "info", "warning", "issue"]

STRONG_VERBS = {
    "architected",
    "automated",
    "built",
    "created",
    "debugged",
    "deployed",
    "designed",
    "developed",
    "drove",
    "engineered",
    "established",
    "implemented",
    "improved",
    "increased",
    "integrated",
    "launched",
    "led",
    "migrated",
    "optimised",
    "optimized",
    "reduced",
    "refactored",
    "scaled",
    "shipped",
    "streamlined",
    "trained",
    "analysed",
    "analyzed",
    "benchmarked",
    "containerised",
    "containerized",
    "cut",
    "delivered",
    "evaluated",
    "fine-tuned",
    "mentored",
    "modelled",
    "modeled",
    "organised",
    "organized",
    "owned",
    "prototyped",
    "published",
    "redesigned",
    "researched",
    "resolved",
    "secured",
    "tested",
    "won",
    "wrote",
    "configured",
    "collaborated",
    "coordinated",
    "achieved",
    "accelerated",
    "authored",
    "boosted",
    "decreased",
    "programmed",
    "visualised",
    "visualized",
    "orchestrated",
    "parallelised",
    "parallelized",
    "productionised",
    "productionized",
    "solved",
}
WEAK_OPENERS = [
    "responsible for",
    "worked on",
    "helped",
    "assisted",
    "involved in",
    "participated in",
    "tasked with",
    "duties included",
    "in charge of",
    "was part of",
    "did",
    "handled",
    "learned",
    "learnt",
    "exposure to",
]
FILLER = re.compile(
    r"\b(hard[- ]working|team player|go-getter|synergy|detail[- ]oriented|self[- ]motivated|passionate|"
    r"result[- ]driven|results[- ]oriented|dynamic|quick learner)\b",
    re.IGNORECASE,
)
_QUANT = re.compile(r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|hundred|thousand|million)\b", re.I)
_STD_HEADINGS = {"education", "experience", "projects", "skills", "summary", "certifications", "achievements"}


class Finding(BaseModel):
    severity: Severity
    message: str
    evidence: list[str] = []


class CategoryScore(BaseModel):
    key: str
    label: str
    score: int  # 0-100
    weight: float
    applicable: bool = True
    explanation: str
    findings: list[Finding]


class WeakBullet(BaseModel):
    text: str
    location: str  # "Experience: Quillstack Labs" / "Project: Campus Ride Share"
    reasons: list[str]


class AnalysisReport(BaseModel):
    rubric_version: str
    overall_score: int
    target_role: str | None
    matched_role_profile: str | None
    categories: list[CategoryScore]
    weak_bullets: list[WeakBullet]
    strengths: list[str]
    top_actions: list[str]
    stats: dict
    disclaimer: str = (
        "This score is CareerPilot's transparent rubric, not a prediction of any employer's applicant tracking "
        "system, and not a hiring likelihood."
    )


def _bullets(pr: ParseResult) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for x in pr.resume.experience:
        out += [(b, f"Experience: {x.company or x.title or 'role'}") for b in x.bullets]
    for p in pr.resume.projects:
        out += [(b, f"Project: {p.name}") for b in p.bullets]
    return out


def _first_word(b: str) -> str:
    m = re.match(r"[A-Za-z-]+", b.strip())
    return m.group(0).lower() if m else ""


def _bullet_issues(b: str) -> list[str]:
    reasons: list[str] = []
    low = b.lower().strip()
    words = len(b.split())
    opener = next((w for w in WEAK_OPENERS if low.startswith(w)), None)
    if opener:
        reasons.append(f"Starts with “{opener}”, which describes a duty rather than what you did.")
    elif _first_word(b) not in STRONG_VERBS:
        reasons.append("Doesn't open with an action verb.")
    if not _QUANT.search(b):
        reasons.append("No number, scale or measurable result.")
    if words < 6:
        reasons.append("Too short to show what was done or why it mattered.")
    elif words > 35:
        reasons.append("Long (over 35 words); recruiters skim, so split or tighten it.")
    return reasons


def _clamp(x: float) -> int:
    return max(0, min(100, round(x)))


def analyze(pr: ParseResult, text: str, target_role: str | None = None) -> AnalysisReport:
    tax = get_taxonomy()
    r = pr.resume
    bullets = _bullets(pr)
    words = len(text.split())
    cats: list[CategoryScore] = []

    # 1. Completeness ---------------------------------------------------------
    checks = [
        ("Email", bool(r.email), 10),
        ("Phone number", bool(r.phone), 8),
        ("Location", bool(r.location), 4),
        ("GitHub or LinkedIn link", any(re.search(r"github|linkedin", x, re.I) for x in r.links), 8),
        ("Education", bool(r.education), 20),
        ("Skills section", bool(r.skills), 18),
        ("Experience or projects", bool(r.experience or r.projects), 22),
        ("Summary", bool(r.summary), 5),
        ("Graduation year", any(e.graduation_year for e in r.education), 5),
    ]
    got = sum(w for _, ok, w in checks if ok)
    findings = [
        Finding(severity="issue" if w >= 10 else "warning", message=f"Missing: {n}.") for n, ok, w in checks if not ok
    ]
    if not findings:
        findings.append(Finding(severity="good", message="All the standard sections and contact details are present."))
    cats.append(
        CategoryScore(
            key="completeness",
            label="Completeness",
            score=_clamp(got),
            weight=0.20,
            explanation="Checks for contact details, links and the sections recruiters expect. Each item has a fixed "
            "number of points.",
            findings=findings,
        )
    )

    # 2. Impact ---------------------------------------------------------------
    if bullets:
        quant = [b for b, _ in bullets if _QUANT.search(b)]
        verb = [b for b, _ in bullets if _first_word(b) in STRONG_VERBS]
        q_ratio, v_ratio = len(quant) / len(bullets), len(verb) / len(bullets)
        score = _clamp(60 * q_ratio + 40 * v_ratio)
        f2 = [
            Finding(
                severity="good" if q_ratio >= 0.5 else "warning",
                message=f"{len(quant)} of {len(bullets)} bullets include a number or measurable result.",
            ),
            Finding(
                severity="good" if v_ratio >= 0.7 else "warning",
                message=f"{len(verb)} of {len(bullets)} bullets open with a strong action verb.",
            ),
        ]
        expl = "60% from how many bullets show measurable results, 40% from how many open with an action verb."
    else:
        score, f2 = 0, [Finding(severity="issue", message="No experience or project bullets were found.")]
        expl = "Needs bullet points under experience or projects to assess."
    cats.append(
        CategoryScore(
            key="impact", label="Impact and achievements", score=score, weight=0.20, explanation=expl, findings=f2
        )
    )

    # 3. Bullet quality -------------------------------------------------------
    weak: list[WeakBullet] = []
    for b, loc in bullets:
        reasons = _bullet_issues(b)
        if len(reasons) >= 2 or any("Starts with" in x for x in reasons):
            weak.append(WeakBullet(text=b, location=loc, reasons=reasons))
    if bullets:
        bq = _clamp(100 * (1 - len(weak) / len(bullets)))
        f3 = (
            [
                Finding(
                    severity="warning", message=f"{len(weak)} bullet(s) need work.", evidence=[w.text for w in weak[:5]]
                )
            ]
            if weak
            else [Finding(severity="good", message="No weak bullets found.")]
        )
    else:
        bq, f3 = 0, [Finding(severity="issue", message="No bullets to assess.")]
    filler = sorted({m.group(0).lower() for m in FILLER.finditer(text)})
    if filler:
        bq = _clamp(bq - 5 * len(filler))
        f3.append(
            Finding(
                severity="warning",
                message="Generic self-descriptions add little; show it with evidence.",
                evidence=filler,
            )
        )
    cats.append(
        CategoryScore(
            key="bullets",
            label="Bullet quality",
            score=bq,
            weight=0.15,
            explanation='A bullet counts as weak if it opens with a duty phrase ("responsible for") or fails two '
            "checks: action verb, measurable result, sensible length. Generic buzzwords cost points.",
            findings=f3,
        )
    )

    # 4. Skills ---------------------------------------------------------------
    known = [s for s in pr.skills if s.category and s.category != "other"]
    cats_present = {s.category for s in known}
    demonstrated = [s for s in known if any(e["section"] in ("projects", "experience") for e in s.evidence)]
    listed_only = [s for s in known if all(e["section"] in ("skills", "summary") for e in s.evidence)]
    breadth = min(1.0, len(known) / 12)
    variety = min(1.0, len(cats_present) / 4)
    proof = len(demonstrated) / len(known) if known else 0
    sk = _clamp(35 * breadth + 25 * variety + 40 * proof)
    f4 = [
        Finding(
            severity="good" if len(known) >= 8 else "warning",
            message=f"{len(known)} recognised technical skills across {len(cats_present)} categories.",
        ),
        Finding(
            severity="good" if proof >= 0.5 else "warning",
            message=f"{len(demonstrated)} skills are backed by a project or role; {len(listed_only)} are only listed.",
            evidence=[s.display for s in listed_only[:8]],
        ),
    ]
    cats.append(
        CategoryScore(
            key="skills",
            label="Skills and evidence",
            score=sk,
            weight=0.15,
            explanation="35% breadth (12+ recognised skills scores full marks), 25% variety (4+ categories such as "
            "languages, frameworks, databases, cloud), 40% how many skills appear in real work, not just a list.",
            findings=f4,
        )
    )

    # 5. Readability for parsers -----------------------------------------------
    rf: list[Finding] = []
    rs = 100.0
    method = pr.extraction.get("method")
    if method == "ocr":
        rs -= 40
        rf.append(
            Finding(severity="issue", message="No text layer; many applicant tracking systems can't read scanned PDFs.")
        )
    else:
        rf.append(Finding(severity="good", message="Text can be selected and extracted."))
    pages = pr.extraction.get("page_count", 1)
    if pages > 2:
        rs -= 15
        rf.append(
            Finding(
                severity="warning", message=f"{pages} pages. One page is usual for students and early-career roles."
            )
        )
    if words < 250:
        rs -= 20
        rf.append(Finding(severity="warning", message=f"Only about {words} words; there may not be enough detail."))
    elif words > 1100:
        rs -= 10
        rf.append(Finding(severity="warning", message=f"About {words} words; consider trimming."))
    found_std = {h for h in _STD_HEADINGS if getattr(r, h if h != "achievements" else "achievements", None)}
    if len(found_std) < 4:
        rs -= 15
        rf.append(
            Finding(
                severity="warning",
                message="Few standard section headings were recognised. Use plain "
                "headings like Education, Experience, Projects, Skills.",
            )
        )
    odd = len(re.findall(r"[^\x00-\x7FÀ-ɏ•–—’“”%₹€£]", text))
    if odd > 20:
        rs -= 10
        rf.append(
            Finding(severity="warning", message="Many icons or special symbols; some parsers drop or misread them.")
        )
    if any("tables" in w for w in pr.warnings):
        rs -= 10
        rf.append(Finding(severity="warning", message="Tables used for layout can be read out of order."))
    cats.append(
        CategoryScore(
            key="readability",
            label="Parser readability",
            score=_clamp(rs),
            weight=0.15,
            explanation="Starts at 100 and subtracts for things that commonly trip up resume parsers: scanned "
            "pages, unusual length, non-standard headings, symbols and layout tables.",
            findings=rf,
        )
    )

    # 6. Repetition -----------------------------------------------------------
    firsts = Counter(_first_word(b) for b, _ in bullets if _first_word(b))
    overused = [w for w, c in firsts.items() if c >= 3]
    dupes = [b for b, c in Counter(b.lower() for b, _ in bullets).items() if c > 1]
    rep = _clamp(100 - 20 * len(overused) - 30 * len(dupes))
    f6 = (
        [Finding(severity="warning", message="Same opening verb used 3+ times.", evidence=overused)] if overused else []
    ) + ([Finding(severity="issue", message="Duplicate bullets.", evidence=dupes)] if dupes else [])
    if not f6:
        f6 = [Finding(severity="good", message="No repeated openings or duplicate bullets.")]
    cats.append(
        CategoryScore(
            key="repetition",
            label="Repetition",
            score=rep,
            weight=0.05,
            explanation="Penalises opening many bullets with the same verb and repeated bullets.",
            findings=f6,
        )
    )

    # 7. Role keywords --------------------------------------------------------
    role = tax.role(target_role)
    have = {s.skill for s in pr.skills}
    if role:
        core_hit = [k for k in role.core if k in have]
        common_hit = [k for k in role.common if k in have]
        kw = _clamp(60 * len(core_hit) / len(role.core) + 40 * min(1.0, len(common_hit) / 8))
        missing_core = [tax.display(k) for k in role.core if k not in have]
        missing_common = [tax.display(k) for k in role.common if k not in have]
        f7 = [
            Finding(
                severity="good" if not missing_core else "warning",
                message=f"{len(core_hit)} of {len(role.core)} core {role.name} skills appear in your resume.",
                evidence=[f"Not mentioned: {', '.join(missing_core)}"] if missing_core else [],
            ),
            Finding(
                severity="info",
                message=f"{len(common_hit)} commonly requested {role.name} skills found.",
                evidence=[f"Often requested but not mentioned: {', '.join(missing_common[:10])}"]
                if missing_common
                else [],
            ),
        ]
        cats.append(
            CategoryScore(
                key="role_keywords",
                label=f"Keywords for {target_role}",
                score=kw,
                weight=0.10,
                explanation="Compares your skills with a curated baseline for this role (60% core skills, 40% commonly "
                'requested ones). "Not mentioned" means not found in your resume, not that you lack the '
                "skill. Add a skill only if you really have it.",
                findings=f7,
            )
        )
    else:
        cats.append(
            CategoryScore(
                key="role_keywords",
                label="Role keywords",
                score=0,
                weight=0.10,
                applicable=False,
                explanation="Pick a target role to compare your keywords against it."
                if not target_role
                else f"There's no keyword baseline for “{target_role}” yet, so this check was skipped.",
                findings=[],
            )
        )

    applicable = [c for c in cats if c.applicable]
    total_w = sum(c.weight for c in applicable)
    overall = _clamp(sum(c.score * c.weight for c in applicable) / total_w) if total_w else 0

    strengths = [f.message for c in applicable for f in c.findings if f.severity == "good"][:5]
    actions: list[str] = []
    for c in sorted(applicable, key=lambda c: c.score * c.weight - c.weight * 100):
        bad = [f for f in c.findings if f.severity in ("issue", "warning")]
        if bad:
            actions.append(f"{c.label}: {bad[0].message}")
        if len(actions) == 3:
            break

    return AnalysisReport(
        rubric_version=RUBRIC_VERSION,
        overall_score=overall,
        target_role=target_role,
        matched_role_profile=role.name if role else None,
        categories=cats,
        weak_bullets=weak,
        strengths=strengths,
        top_actions=actions,
        stats={"words": words, "bullets": len(bullets), "skills_recognised": len(known), "pages": pages},
    )
