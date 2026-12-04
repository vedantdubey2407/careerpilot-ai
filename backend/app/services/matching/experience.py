"""Experience from dated resume roles.

Dates are stored as written ("Jun 2025", "06/2025", "2024", "Present"). We parse them to month
indexes, merge overlapping roles (two concurrent jobs don't count twice), and report full-time and
internship months separately. Roles whose dates can't be parsed are counted as `undated` and add no
months: we never guess a duration.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

_MONTHS = {
    m: i + 1
    for i, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ]
    )
    for m in names
}
_PRESENT = re.compile(r"^(present|current|now|till date|to date|ongoing|today)$", re.IGNORECASE)
_MON_YEAR = re.compile(r"^([a-z]+)\.?,?\s*'?(\d{2}|\d{4})$", re.IGNORECASE)
_NUM_YEAR = re.compile(r"^(\d{1,2})\s*[/.-]\s*(\d{4})$")
_YEAR_NUM = re.compile(r"^(\d{4})\s*[/.-]\s*(\d{1,2})$")
_YEAR = re.compile(r"^(\d{4})$")


def _year(y: str) -> int:
    v = int(y)
    return 2000 + v if v < 100 else v


def parse_month(value: str | None, today: date, *, is_end: bool = False) -> int | None:
    """Month index (year*12 + month-1), or None if unparseable. A bare year means January for a start
    and December for an end (or today's month if that's earlier)."""
    if not value:
        return None
    v = value.strip().strip(".")
    now = today.year * 12 + today.month - 1
    if _PRESENT.match(v):
        return now if is_end else None
    if m := _MON_YEAR.match(v):
        mon = _MONTHS.get(m.group(1).lower())
        if mon is None:
            return None
        return _year(m.group(2)) * 12 + mon - 1
    if m := _NUM_YEAR.match(v):
        mon = int(m.group(1))
        return _year(m.group(2)) * 12 + mon - 1 if 1 <= mon <= 12 else None
    if m := _YEAR_NUM.match(v):
        mon = int(m.group(2))
        return int(m.group(1)) * 12 + mon - 1 if 1 <= mon <= 12 else None
    if m := _YEAR.match(v):
        y = int(m.group(1))
        return min(y * 12 + 11, now) if is_end else y * 12
    return None


@dataclass
class ExperienceSummary:
    job_months: int = 0
    internship_months: int = 0
    dated_roles: int = 0
    undated_roles: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def total_months(self) -> int:
        return self.job_months + self.internship_months

    @property
    def effective_years(self) -> float:
        """Full-time months count fully; internship months count half (they're real experience, but
        shorter and supervised). Documented in docs/AI_ARCHITECTURE.md."""
        return round((self.job_months + 0.5 * self.internship_months) / 12, 2)


def _merge(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for s, e in sorted(intervals):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def _months(intervals: list[tuple[int, int]]) -> int:
    # Inclusive months: "Jun 2025 – Aug 2025" is 3 months.
    return sum(e - s + 1 for s, e in _merge(intervals))


def summarize_experience(experience: list[dict], today: date | None = None) -> ExperienceSummary:
    today = today or date.today()
    jobs: list[tuple[int, int]] = []
    interns: list[tuple[int, int]] = []
    summary = ExperienceSummary()
    for role in experience or []:
        start = parse_month(role.get("start"), today)
        end = parse_month(role.get("end"), today, is_end=True)
        if end is None and not role.get("end") and start is not None:
            end = start  # a single date: count one month, not "until now"
        if start is None or end is None or end < start:
            summary.undated_roles += 1
            continue
        summary.dated_roles += 1
        kind = role.get("kind") or "other"
        title = (role.get("title") or "").lower()
        if kind == "internship" or re.search(r"\bintern(ship)?\b|\btrainee\b", title):
            interns.append((start, end))
        elif kind == "job":
            jobs.append((start, end))
        else:
            summary.notes.append(f"Not counted as work experience: {role.get('title') or 'untitled role'}")
            summary.dated_roles -= 1
    # An internship that overlaps a full-time job isn't counted twice.
    job_m = _merge(jobs)
    intern_only: list[tuple[int, int]] = []
    for s, e in _merge(interns):
        cur = s
        for js, je in job_m:
            if je < cur or js > e:
                continue
            if js > cur:
                intern_only.append((cur, js - 1))
            cur = max(cur, je + 1)
        if cur <= e:
            intern_only.append((cur, e))
    summary.job_months = _months(jobs)
    summary.internship_months = _months(intern_only)
    if summary.undated_roles:
        summary.notes.append(f"{summary.undated_roles} role(s) without parseable dates were not counted.")
    return summary
