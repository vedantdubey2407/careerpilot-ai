"""Grounding: every value the LLM returns must be traceable to the resume text.

LLMs sometimes "helpfully" add skills or tidy up job titles into things the candidate never wrote.
Anything that can't be found in the source text is dropped and reported, never silently kept.
"""

from __future__ import annotations

import re

_STOP = {
    "a",
    "an",
    "the",
    "and",
    "or",
    "of",
    "in",
    "on",
    "for",
    "to",
    "with",
    "by",
    "at",
    "as",
    "from",
    "using",
    "via",
    "into",
    "my",
    "our",
    "is",
    "was",
    "were",
    "be",
    "it",
    "its",
    "this",
    "that",
}


def _norm(s: str) -> str:
    s = s.lower().replace("&", " and ")
    s = re.sub(r"[^\w+#%./]", " ", s)
    s = re.sub(r"(?<=\w)[./](?=\s|$)", " ", s)  # drop trailing dots/slashes from tokens
    return re.sub(r"\s+", " ", s).strip()


class Grounder:
    def __init__(self, source: str):
        self.text = " " + _norm(source) + " "
        self.tokens = set(self.text.split())
        self.digits = set(re.findall(r"\d+(?:[.,]\d+)?", source.replace(",", "")))

    def phrase(self, value: str | None) -> bool:
        """Short values (names, titles, skills): literal match, or near-all tokens present."""
        if not value:
            return False
        v = _norm(value)
        if not v:
            return False
        if f" {v} " in self.text:
            return True
        toks = v.split()
        hits = sum(t in self.tokens for t in toks)
        return hits == len(toks) if len(toks) <= 3 else hits / len(toks) >= 0.85

    def sentence(self, value: str | None, threshold: float = 0.75) -> bool:
        """Longer text (bullets): most content words present, and every number present."""
        if not value:
            return False
        if not self.numbers_ok(value):
            return False
        toks = [t for t in _norm(value).split() if t not in _STOP]
        if not toks:
            return False
        return sum(t in self.tokens for t in toks) / len(toks) >= threshold

    def numbers_ok(self, value: str) -> bool:
        nums = re.findall(r"\d+(?:[.,]\d+)?", value.replace(",", ""))
        return all(n in self.digits for n in nums)

    def year(self, y: int | None) -> bool:
        return y is None or str(y) in self.digits
