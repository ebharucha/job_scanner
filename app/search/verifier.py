"""Fetch live postings, verify publication dates, and enforce the lookback window."""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

import requests
from bs4 import BeautifulSoup

from ..config import get_settings
from .base import (
    RawPosting,
    is_generic_job_url,
    is_generic_listing,
    is_job_posting_url,
    is_search_result_match,
    normalize_url,
)

_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_RELATIVE_RE = re.compile(r"\b(\d{1,3})\s*(?:day|days|d)\s*ago\b", re.I)
_RELATIVE_WEEKS_RE = re.compile(r"\b(\d{1,3})\s*(?:week|weeks|w)\s*ago\b", re.I)
_RELATIVE_MONTHS_RE = re.compile(r"\b(\d{1,2})\s*(?:month|months|mo)\s*ago\b", re.I)
_RELATIVE_PLUS_RE = re.compile(r"\b(\d{1,3})\s*(?:day|days|d)\s*\+", re.I)
_POSTED_RE = re.compile(
    r"\b(?:posted|published|date\s+posted|date\s+published)\s*(?:on\s*)?(.{0,80})",
    re.I,
)
_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MONTH_DAY_RE = re.compile(
    r"\b(january|february|march|april|may|june|july|august|september|sept|september|"
    r"october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)"
    r"\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(20\d{2}))?\b",
    re.I,
)


def parse_date(value: Any) -> date | None:
    """Best-effort conversion of a provider or page date into a calendar date."""
    today = date.today()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = value / 1000 if value > 10_000_000_000 else value
        try:
            return datetime.fromtimestamp(seconds, tz=timezone.utc).date()
        except (ValueError, OSError, OverflowError):
            return None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    lowered = text.lower()
    if lowered in ("today", "just now"):
        return today
    if lowered == "yesterday":
        return today - timedelta(days=1)
    plus = _RELATIVE_PLUS_RE.search(text)
    if plus:
        return today - timedelta(days=int(plus.group(1)))
    for pattern, unit in (
        (_RELATIVE_RE, "days"),
        (_RELATIVE_WEEKS_RE, "weeks"),
        (_RELATIVE_MONTHS_RE, "months"),
    ):
        match = pattern.search(text)
        if match:
            count = int(match.group(1))
            if unit == "days":
                return today - timedelta(days=count)
            if unit == "weeks":
                return today - timedelta(weeks=count)
            return today - timedelta(days=30 * count)

    iso_text = text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(iso_text).date()
    except ValueError:
        pass
    match = _DATE_RE.search(text)
    if match:
        try:
            return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
        except ValueError:
            return None
    month_match = _MONTH_DAY_RE.search(text)
    if month_match:
        month = _MONTHS.get(month_match.group(1).lower())
        day = int(month_match.group(2))
        year = int(month_match.group(3)) if month_match.group(3) else today.year
        try:
            found = date(year, month, day)
        except (TypeError, ValueError):
            return None
        if found > today + timedelta(days=1):
            try:
                found = date(year - 1, month, day)
            except ValueError:
                return None
        return found
    return None


def _posted_date_from_text(text: str) -> date | None:
    """Find the most recent explicit posted/published date in page text."""
    found_dates: list[date] = []
    for match in _POSTED_RE.finditer(text or ""):
        parsed = parse_date(match.group(1))
        if parsed and parsed <= date.today() + timedelta(days=1):
            found_dates.append(parsed)
    return max(found_dates) if found_dates else None


def _walk_jsonld(node: Any) -> date | None:
    if isinstance(node, dict):
        for key in ("datePosted", "datePublished", "dateCreated", "uploadDate"):
            if key in node:
                found = parse_date(node[key])
                if found:
                    return found
        for value in node.values():
            found = _walk_jsonld(value)
            if found:
                return found
    elif isinstance(node, list):
        for item in node:
            found = _walk_jsonld(item)
            if found:
                return found
    return None


def _walk_dicts(node: Any):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk_dicts(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk_dicts(item)


def _page_job_meta(soup: BeautifulSoup) -> tuple[str, str]:
    """Read the posting title and hiring company from JSON-LD when present."""
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text() or ""
        try:
            parsed = json.loads(raw)
        except (ValueError, TypeError):
            continue
        for item in _walk_dicts(parsed):
            if str(item.get("@type") or "").lower() not in ("jobposting", "job posting"):
                continue
            title = str(item.get("title") or item.get("name") or "").strip()
            org = item.get("hiringOrganization") or item.get("organization")
            if isinstance(org, dict):
                org = org.get("name")
            company = str(org or "").strip()
            if title or company:
                return title, company
    return "", ""


def _page_date(soup: BeautifulSoup) -> date | None:
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text() or ""
        try:
            found = _walk_jsonld(json.loads(raw))
        except (ValueError, TypeError):
            continue
        if found:
            return found
    for selector in (
        {"attrs": {"property": "article:published_time"}},
        {"attrs": {"name": "date"}},
        {"attrs": {"name": "publish_date"}},
        {"attrs": {"itemprop": "datePublished"}},
    ):
        tag = soup.find("meta", **selector)
        if tag and tag.get("content"):
            found = parse_date(tag["content"])
            if found:
                return found
    time_tag = soup.find("time", attrs={"datetime": True})
    if time_tag:
        return parse_date(time_tag["datetime"])
    return None


@dataclass
class VerifiedPosting:
    posting: RawPosting
    posted_date: date | None
    days_ago: int | None
    date_verified: bool
    posted_text: str
    page_text: str
    page_title: str = ""
    page_company: str = ""

    @property
    def display_title(self) -> str:
        return self.page_title or self.posting.title

    @property
    def display_company(self) -> str:
        return self.page_company or self.posting.company

    @property
    def url(self) -> str:
        return self.posting.url

    @property
    def source(self) -> str:
        return self.posting.source


def verify_posting(posting: RawPosting, lookback_days: int) -> VerifiedPosting | None:
    """Return a verified candidate, or None if the date proves it is too old."""
    today = date.today()
    provider_date = parse_date(posting.provider_date)
    page_date: date | None = None
    page_text = ""
    page_title = ""
    page_company = ""

    try:
        response = requests.get(
            posting.url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (compatible; InternshipMatcher/1.0; +local research tool)"
                ),
                "Accept": "text/html,application/xhtml+xml",
            },
            timeout=min(12, get_settings().search_timeout_seconds),
            allow_redirects=True,
        )
        if response.ok and response.text:
            soup = BeautifulSoup(response.text, "html.parser")
            page_date = _page_date(soup)
            job_title, job_company = _page_job_meta(soup)
            title_tag = soup.find("title")
            page_title = job_title or (title_tag.get_text(" ", strip=True) if title_tag else "")
            og_title = soup.find("meta", attrs={"property": "og:title"})
            if not page_title and og_title and og_title.get("content"):
                page_title = og_title["content"].strip()
            page_title = page_title[:200]
            page_company = job_company[:120]
            if not page_company:
                og_site = soup.find("meta", attrs={"property": "og:site_name"})
                if og_site and og_site.get("content"):
                    page_company = og_site["content"].strip()[:120]
            for tag in soup(["script", "style", "noscript", "svg"]):
                tag.decompose()
            page_text = re.sub(r"\s+", " ", soup.get_text(" ")).strip()[:3500]
    except Exception:
        # Provider date may still be usable; lack of a page never blocks by itself.
        pass

    if is_generic_listing(posting.title) and (not page_title or is_generic_listing(page_title)):
        return None
    if not page_title and (
        not is_job_posting_url(posting.url) or is_generic_job_url(posting.url)
    ):
        return None
    if page_title and not is_search_result_match(
        posting.title, posting.company, page_title,
        page_company or posting.company, posting.url,
    ):
        return None
    if not page_title and not is_search_result_match(
        posting.title, posting.company, "", "", posting.url
    ):
        return None

    # Use the oldest trustworthy date we can find. This prevents a stale provider
    # or page cache from slipping an older posting through the lookback filter.
    text_date = _posted_date_from_text(" ".join((posting.snippet, page_text)))
    snippet_date = parse_date(posting.snippet) if posting.snippet else None
    dated = [
        value
        for value in (page_date, text_date, snippet_date, provider_date)
        if value is not None and value <= today + timedelta(days=1)
    ]
    posted_date = min(dated) if dated else None
    date_verified = posted_date is not None
    if page_company and not posting.company:
        posting.company = page_company

    if date_verified:
        assert posted_date is not None
        days_ago = max(0, (today - posted_date).days)
        if days_ago > lookback_days:
            return None
        unit = "day" if days_ago == 1 else "days"
        posted_text = f"{posted_date.isoformat()} ({days_ago} {unit} ago)"
    else:
        days_ago = None
        raw = posting.provider_date.strip()
        posted_text = f"{raw} (unverified)" if raw else "Date not verifiable from source"

    return VerifiedPosting(
        posting=posting,
        posted_date=posted_date,
        days_ago=days_ago,
        date_verified=date_verified,
        posted_text=posted_text,
        page_text=page_text,
        page_title=page_title,
        page_company=page_company,
    )

def verify_all(postings: list[RawPosting], lookback_days: int) -> list[VerifiedPosting]:
    unique: dict[str, RawPosting] = {}
    for posting in postings:
        key = normalize_url(posting.url)
        if not key or key in unique:
            continue
        unique[key] = posting

    limit = get_settings().max_postings_to_verify
    candidates = list(unique.values())[:limit]
    verified: list[VerifiedPosting] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {
            pool.submit(verify_posting, posting, lookback_days): posting
            for posting in candidates
        }
        for future in as_completed(futures):
            try:
                result = future.result()
            except Exception:
                result = None
            if result is not None:
                verified.append(result)
    return verified
