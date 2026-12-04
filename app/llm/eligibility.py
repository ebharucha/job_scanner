"""Deterministic graduation-year checks that override the LLM's judgement."""

from __future__ import annotations

import re

_YEAR = r"20\d{2}"
_GRAD_WORDS = r"graduat|class\s+of|graduating\s+year"
_SENTENCE_SPLIT = re.compile(r"[.\n;]")
_YEAR_RE = re.compile(rf"\b{_YEAR}\b")
_RANGE_RE = re.compile(rf"\b({_YEAR})\s*(?:-|–|—|to|through|and)\s*({_YEAR})\b", re.I)

_EXPLICIT_CV_PATTERNS = [
    re.compile(
        r"\b(?:expected|anticipated|projected)\s+graduation\s*:?"
        rf"[^.\n;]{{0,60}}?\b({_YEAR})\b",
        re.I,
    ),
    re.compile(
        rf"\bgraduation\s*(?:date)?\s*:?[^.\n;]{{0,60}}?\b({_YEAR})\b",
        re.I,
    ),
    re.compile(rf"\bclass\s+of\s*['\"]?({_YEAR})\b", re.I),
]

_YEAR_OF_STUDY_PATTERNS = [
    # Completing sophomore year in 2027 => graduating in 2029.
    (re.compile(
        r"\b(?:complete|completed|completes|finish|finishes|ending)\b[^.\n;]{0,80}"
        r"\bsophomore\b[^.\n;]{0,80}"
        rf"\b({_YEAR})\b",
        re.I,
    ), 2),
    (re.compile(
        r"\b(?:complete|completed|completes|finish|finishes|ending)\b[^.\n;]{0,80}"
        r"\bjunior\b[^.\n;]{0,80}"
        rf"\b({_YEAR})\b",
        re.I,
    ), 1),
]


def graduation_year_from_cv(cv_text: str) -> int | None:
    """Return the student's expected graduation year when it can be inferred."""
    text = (cv_text or "").strip()
    if not text:
        return None

    for pattern in _EXPLICIT_CV_PATTERNS:
        match = pattern.search(text)
        if match:
            return int(match.group(1))

    for pattern, offset in _YEAR_OF_STUDY_PATTERNS:
        match = pattern.search(text)
        if match:
            return int(match.group(1)) + offset
    return None


def posting_graduation_years(text: str) -> set[int]:
    """
    Extract graduation years explicitly required by a posting.

    Only sentences that mention graduation/class year contribute years, so a
    title such as "2027 Summer Intern" is not treated as an eligibility rule.
    """
    years: set[int] = set()
    for sentence in _SENTENCE_SPLIT.split(text or ""):
        if not re.search(_GRAD_WORDS, sentence, re.I):
            continue
        for match in _RANGE_RE.finditer(sentence):
            start, end = int(match.group(1)), int(match.group(2))
            lo, hi = min(start, end), max(start, end)
            for value in range(lo, hi + 1):
                if 2020 <= value <= 2040:
                    years.add(value)
        for year in _YEAR_RE.findall(sentence):
            value = int(year)
            if 2020 <= value <= 2040:
                years.add(value)
    return years


def has_graduation_mismatch(cv_text: str, posting_text: str) -> bool:
    """True when the CV graduation year is explicitly excluded by the posting."""
    cv_year = graduation_year_from_cv(cv_text)
    required_years = posting_graduation_years(posting_text)
    return bool(cv_year and required_years and cv_year not in required_years)
