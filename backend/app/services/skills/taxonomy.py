"""Curated skill taxonomy: normalization and evidence-preserving matching.

Matching rules:
- Aliases are matched case-insensitively with technology-aware word boundaries (so "C" does not match
  inside "C++" or "Objective-C", and "js" does not match inside "Node.js").
- `case_sensitive` entries match their display form only with exact case ("Go", "R", "Excel"), because
  the lowercase forms are common English words.
- `skills_section_only` entries ("Go", "R", "C", "Julia") are matched only inside a skills section,
  where the context makes them unambiguous.
- Abbreviation entries carry `canonical` and resolve to their full skill.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

_TAXONOMY_PATH = Path(__file__).with_name("taxonomy.json")
_BEFORE = r"(?<![\w+#.-])"
_AFTER = r"(?![\w+#-])"


@dataclass(frozen=True)
class SkillDef:
    name: str
    display: str
    category: str
    aliases: tuple[str, ...]
    case_sensitive: bool
    skills_section_only: bool
    canonical: str | None


@dataclass(frozen=True)
class SkillMatch:
    name: str  # canonical skill name
    matched_text: str
    start: int
    end: int


@dataclass(frozen=True)
class RoleProfile:
    name: str
    aliases: tuple[str, ...]
    core: tuple[str, ...]
    common: tuple[str, ...]


class Taxonomy:
    def __init__(self, data: dict):
        self.version: str = data["version"]
        self.skills: dict[str, SkillDef] = {}
        for s in data["skills"]:
            self.skills[s["name"]] = SkillDef(
                name=s["name"],
                display=s["display"],
                category=s["category"],
                aliases=tuple(a.lower() for a in s["aliases"]),
                case_sensitive=s["case_sensitive"],
                skills_section_only=s["skills_section_only"],
                canonical=s.get("canonical"),
            )
        self.roles: dict[str, RoleProfile] = {
            k: RoleProfile(k, tuple(v["aliases"]), tuple(v["core"]), tuple(v["common"]))
            for k, v in data["roles"].items()
        }
        self._lookup: dict[str, str] = {}
        for sd in self.skills.values():
            target = sd.canonical or sd.name
            for key in (sd.name, sd.display.lower(), *sd.aliases):
                if not sd.case_sensitive or key != sd.display.lower():
                    self._lookup.setdefault(_norm_key(key), target)
            if sd.case_sensitive:
                self._lookup.setdefault(f"cs:{sd.display}", target)
        self._patterns = self._compile()

    def _compile(self) -> list[tuple[re.Pattern[str], str, bool]]:
        pats: list[tuple[re.Pattern[str], str, bool]] = []
        for sd in self.skills.values():
            target = sd.canonical or sd.name
            terms_ci = set(sd.aliases)
            if not sd.case_sensitive:
                terms_ci.add(sd.display.lower())
            # Longest terms first so "spring boot" wins over "spring".
            for term in sorted(terms_ci, key=len, reverse=True):
                pats.append(
                    (re.compile(_BEFORE + re.escape(term) + _AFTER, re.IGNORECASE), target, sd.skills_section_only)
                )
            if sd.case_sensitive:
                pats.append((re.compile(_BEFORE + re.escape(sd.display) + _AFTER), target, sd.skills_section_only))
        pats.sort(key=lambda p: len(p[0].pattern), reverse=True)
        return pats

    def normalize(self, raw: str) -> str | None:
        """Map free text ("ReactJS", "postgres") to a canonical skill name, or None if unknown."""
        raw = raw.strip()
        if not raw:
            return None
        hit = self._lookup.get(f"cs:{raw}")
        if hit:
            return hit
        return self._lookup.get(_norm_key(raw))

    def find(self, text: str, *, skills_section: bool = False) -> list[SkillMatch]:
        """All non-overlapping skill mentions in `text`, longest match first."""
        taken: list[tuple[int, int]] = []
        found: list[SkillMatch] = []
        for pat, target, section_only in self._patterns:
            if section_only and not skills_section:
                continue
            for m in pat.finditer(text):
                s, e = m.span()
                if any(s < te and e > ts for ts, te in taken):
                    continue
                taken.append((s, e))
                found.append(SkillMatch(target, m.group(0), s, e))
        found.sort(key=lambda x: x.start)
        return found

    def display(self, name: str) -> str:
        sd = self.skills.get(name)
        return sd.display if sd else name

    def category(self, name: str) -> str | None:
        sd = self.skills.get(name)
        return sd.category if sd else None

    def role(self, text: str | None) -> RoleProfile | None:
        """Best-effort match of a free-text target role to a baseline role profile."""
        if not text:
            return None
        t = _norm_key(text)
        for r in self.roles.values():
            if t == _norm_key(r.name) or t in (_norm_key(a) for a in r.aliases):
                return r
        for r in self.roles.values():
            keys = [_norm_key(r.name), *(_norm_key(a) for a in r.aliases)]
            if any(k in t or t in k for k in keys if len(k) > 3):
                return r
        return None


def _norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


@lru_cache
def get_taxonomy() -> Taxonomy:
    return Taxonomy(json.loads(_TAXONOMY_PATH.read_text()))
