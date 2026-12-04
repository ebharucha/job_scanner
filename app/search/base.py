"""Shared types and query construction for job search providers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKS = [
    "Mechanical Engineering",
    "Aerospace",
    "Defense",
    "Automotive",
    "Financial Services",
    "Technology Services",
    "Quantitative Finance",
    "Data Analytics",
    "Product Management",
    "Technology Consulting",
]
TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "gclid", "fbclid", "mc_cid", "mc_eid", "ref", "referrer", "source",
}

_WORD_RE = re.compile(r"[a-z0-9]+")
_TITLE_STOPWORDS = {
    "2026", "2027", "2028", "2029", "2030",
    "intern", "internship", "internships", "summer", "winter", "spring", "fall",
    "co", "op", "program", "student", "students", "class", "job", "jobs",
    "career", "careers", "available", "role", "roles", "the", "and", "at", "in",
}
_COMPANY_SUFFIXES = {
    "inc", "incorporated", "llc", "ltd", "limited", "corp", "corporation",
    "company", "co", "plc", "gmbh", "pte", "pty", "group", "holdings",
}
_GENERIC_COMPANIES = {
    "linkedin", "indeed", "internships com", "built in", "builtin", "hiring cafe",
    "jobleads", "simplify", "newgrad", "workplacediversity", "talenthub",
    "kadoa", "hiringcafe", "jobstreet", "monster", "ziprecruiter", "glassdoor",
}
_STEM_OVERRIDES = {
    "engineering": "engineer",
    "engineering's": "engineer",
    "analytics": "analytic",
    "robotics": "robot",
    "systems": "system",
}
_ROLE_HINTS = {
    "engineer", "mechanical", "aerospace", "software", "developer", "data", "analyst",
    "finance", "financial", "quant", "quantitative", "technology", "product", "consult",
    "risk", "trading", "cyber", "cloud", "platform", "operations", "marketing", "sales",
    "manufacturing", "design", "quality", "electrical", "industrial", "supply", "business",
    "investment", "banking", "infrastructure", "analytic", "machine", "learning", "research",
    "account", "audit", "tax", "legal", "hr", "recruit", "strateg", "mechatron", "robot",
    "defense", "advisory", "activism", "shareholder", "spaceflight", "exterior", "interior",
    "aviation", "credit", "insurance", "equity", "market", "capital", "asset", "portfolio",
    "compliance", "supply", "procurement", "logistics", "nuclear", "propulsion", "vehicle",
}
_GENERIC_TITLE_WORDS = re.compile(
    r"\b(jobs?|careers?|browse|search|openings?|annonces|opportunities|"
    r"available\s+roles|all\s+opportunities|job\s+board)\b",
    re.I,
)
_TRACK_TERMS = (
    "engineer", "marketing", "finance", "sales", "human resources", "hr",
    "operations", "r&d", "information technology", " it ",
)
_JOB_URL_RE = re.compile(
    r"(jobs?|careers?|postings?|positions?|openings?|apply|internships?|"
    r"vacanc(?:y|ies)|opportunities)",
    re.I,
)
_GENERIC_URL_SEGMENTS = {
    "job", "jobs", "career", "careers", "internship", "internships",
    "opening", "openings", "position", "positions", "search", "browse",
    "opportunities", "vacancies",
}
_SITE_SUFFIXES = {
    "newgrad.ai", "talenthub", "built in", "built in nyc", "built in la",
    "built in colorado", "built in chicago", "linkedin", "indeed", "hiring cafe",
    "hiringcafe", "jobleads", "simplify", "jobstreet", "glassdoor", "monster",
    "ziprecruiter", "internships.com",
}


def clean_role_title(value: str, company: str = "", location: str = "") -> str:
    """Remove aggregator suffixes and mojibake from a scraped role title."""
    title = (value or "").replace("\ufffd", "–").strip()
    parts = [part.strip() for part in title.split("|")]
    while len(parts) > 1:
        tail = parts[-1].lower()
        is_site = (
            tail in _SITE_SUFFIXES
            or re.fullmatch(r"[\w.-]+\.(?:com|ai|io|org|net|co|jobs)", tail) is not None
            or any(tail.startswith(site) for site in _SITE_SUFFIXES)
        )
        if not is_site:
            break
        parts.pop()
    title = " | ".join(parts).strip()
    if company:
        org = re.escape(company.strip())
        title = re.sub(rf"\s*\|\s*{org}\s*$", "", title, flags=re.I)
        title = re.sub(rf"\s+at\s+{org}\b.*$", "", title, flags=re.I)
        title = re.sub(rf"\s+[-–—]\s+{org}\b.*$", "", title, flags=re.I)
    if location:
        place = re.escape(location.strip())
        title = re.sub(rf"\s+[-–—]\s+{place}\s*$", "", title, flags=re.I)
    return title.strip(" -–—|").strip()


def is_job_posting_url(url: str) -> bool:
    """True when a URL path/host looks like a specific job page, not a blog or profile."""
    parts = urlsplit(url or "")
    return bool(_JOB_URL_RE.search(f"{parts.hostname or ''}{parts.path}{parts.query}"))


def is_generic_job_url(url: str) -> bool:
    """True for job-board landing pages such as ``/jobs/internships``."""
    path = urlsplit(url or "").path.rstrip("/")
    if not path:
        return True
    last = path.rsplit("/", 1)[-1].lower()
    return last in _GENERIC_URL_SEGMENTS


@dataclass
class RawPosting:
    title: str
    company: str
    url: str
    snippet: str
    source: str
    provider_date: str = ""
    location: str = ""
    description: str = ""


@dataclass
class SearchProvider:
    name: str
    configured: bool
    warnings: list[str] = field(default_factory=list)

    def search(self, query: str, lookback_days: int, max_results: int) -> list[RawPosting]:
        raise NotImplementedError


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        return ""
    host = (parts.hostname or "").lower()
    if not host:
        return ""
    port = f":{parts.port}" if parts.port and parts.port not in (80, 443) else ""
    path = parts.path.rstrip("/") or "/"
    query = urlencode(
        sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() not in TRACKING_PARAMS)
    )
    return urlunsplit((scheme, host + port, path, query, ""))


def _tokens(value: str) -> list[str]:
    return _WORD_RE.findall((value or "").lower())


def _stem(token: str) -> str:
    token = _STEM_OVERRIDES.get(token, token)
    if token.endswith("ies") and len(token) > 4:
        return token[:-3] + "y"
    if token.endswith("s") and len(token) > 4 and not token.endswith("ss"):
        return token[:-1]
    return token


def normalize_company(value: str) -> str:
    tokens = [token for token in _tokens(value) if token not in _COMPANY_SUFFIXES]
    return " ".join(tokens)


def normalize_location(value: str) -> str:
    text = (value or "").split("|")[0].split("·")[0].split(",")[0]
    ignored = {"remote", "united", "states", "usa", "us", "singapore", "onsite", "on"}
    tokens = [
        token
        for token in _tokens(text)
        if token not in ignored and not (len(token) == 2 and token.isalpha())
    ]
    return " ".join(tokens)


def normalize_title(value: str) -> str:
    """Reduce a job title to meaningful matching tokens."""
    title = (value or "").split("|")[0].split("·")[0]
    tokens = [
        _stem(token)
        for token in _tokens(title)
        if token not in _TITLE_STOPWORDS and not token.isdigit()
    ]
    return " ".join(tokens)


def canonical_job_key(role_name: str, company: str, location: str) -> str:
    """Stable identity for the same role reposted on a different URL."""
    title = " ".join(sorted(set(normalize_title(role_name).split())))
    org = normalize_company(company)
    place = normalize_location(location)
    return f"{org}::{title}::{place}"


def token_similarity(left: str, right: str) -> float:
    a = set(normalize_title(left).split())
    b = set(normalize_title(right).split())
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def is_same_job(
    left_title: str, left_company: str, left_location: str,
    right_title: str, right_company: str, right_location: str,
) -> bool:
    """Fuzzy identity check for aggregator copies of the same posting."""
    left_org = set(normalize_company(left_company).split())
    right_org = set(normalize_company(right_company).split())
    if left_org and right_org and not (left_org & right_org):
        return False
    left_place = set(normalize_location(left_location).split())
    right_place = set(normalize_location(right_location).split())
    if left_place and right_place and not (left_place & right_place):
        return False
    return token_similarity(left_title, right_title) >= 0.55


def is_generic_listing(title: str) -> bool:
    """True for browse pages and program hubs that are not one specific role."""
    lower = (title or "").strip().lower()
    if not lower:
        return True
    if _GENERIC_TITLE_WORDS.search(lower):
        return True
    parenthetical = re.search(r"\(([^)]*,[^)]*)\)", lower)
    if parenthetical:
        items = [item.strip() for item in parenthetical.group(1).split(",") if item.strip()]
        track_items = [
            item
            for item in items
            if any(term.strip() in item for term in _TRACK_TERMS)
        ]
        if len(track_items) >= 3:
            return True
    tokens = set(normalize_title(title).split())
    if not tokens:
        return True
    if ("internship" in lower or "internships" in lower) and not (tokens & _ROLE_HINTS):
        return True
    return False


def _url_slug_tokens(url: str) -> set[str]:
    slug = urlsplit(url or "").path.rstrip("/").split("/")[-1]
    slug = re.sub(r"[-_]+", " ", slug)
    tokens = []
    for token in _tokens(slug):
        if len(token) <= 2 or token.isdigit():
            continue
        if re.fullmatch(r"[a-f0-9]{8,}", token):
            continue
        if token in _TITLE_STOPWORDS:
            continue
        tokens.append(_stem(token))
    return set(tokens)


def is_search_result_match(
    result_title: str, result_company: str, page_title: str, page_company: str, url: str = ""
) -> bool:
    """Reject search snippets whose URL leads to a different role/company."""
    if page_title and token_similarity(result_title, page_title) < 0.30:
        return False
    result_org = normalize_company(result_company)
    page_org = normalize_company(page_company)
    if result_org and page_org and page_org not in _GENERIC_COMPANIES:
        if not (set(result_org.split()) & set(page_org.split())):
            return False
    if page_title:
        return True

    # With no page title, only reject when the slug clearly names a job title
    # that shares nothing with the search result. Opaque IDs and URLs with no
    # role words stay usable.
    result_tokens = set(normalize_title(result_title).split())
    slug_tokens = _url_slug_tokens(url)
    if len(slug_tokens) >= 2 and (slug_tokens & _ROLE_HINTS):
        overlap = len(slug_tokens & result_tokens)
        if overlap / min(len(result_tokens), len(slug_tokens)) < 0.34:
            return False
    return True


def build_queries(
    keywords: str, graduation_year: int | None = None, target_regions: str = "USA Singapore"
) -> list[str]:
    """
    Build live-search queries.

    The graduation year comes from the uploaded CV when available. Using the
    calendar year here silently drops students whose class year is further out.
    """
    raw = [item.strip() for item in (keywords or "").split(",") if item.strip()]
    tracks = raw[:10] if raw else TRACKS
    graduate_year = graduation_year or (date.today().year + 2)
    region_clause = f"({target_regions})"
    return [
        f'"{track}" summer internship class of {graduate_year} {region_clause}'
        for track in tracks
    ]
