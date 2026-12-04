"""Direct Greenhouse and Lever public job-board APIs (no API key required)."""

from __future__ import annotations

from datetime import datetime, timezone

import requests

from ..config import get_settings
from .base import RawPosting, SearchProvider


def _split_tokens(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


def _lever_date(raw: str) -> str:
    try:
        return datetime.fromtimestamp(int(raw) / 1000, tz=timezone.utc).date().isoformat()
    except (TypeError, ValueError, OSError):
        return ""


class BoardProvider(SearchProvider):
    def __init__(self) -> None:
        settings = get_settings()
        self.greenhouse = _split_tokens(settings.greenhouse_companies)
        self.lever = _split_tokens(settings.lever_companies)
        super().__init__(name="boards", configured=bool(self.greenhouse or self.lever))

    def _fetch(self, url: str) -> dict | list | None:
        try:
            response = requests.get(
                url,
                headers={"User-Agent": "InternshipMatcher/1.0 (+local)"},
                timeout=get_settings().search_timeout_seconds,
            )
            response.raise_for_status()
            return response.json()
        except Exception as exc:
            self.warnings.append(f"Board request failed ({url}): {exc}")
            return None

    def search(self, query: str, lookback_days: int, max_results: int) -> list[RawPosting]:
        if not self.configured:
            return []
        results: list[RawPosting] = []

        for token in self.greenhouse:
            payload = self._fetch(
                f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
            )
            if not isinstance(payload, dict):
                continue
            for job in payload.get("jobs", []):
                url = str(job.get("absolute_url") or "")
                if not url:
                    continue
                company = str(job.get("company") or "") or token.replace("-", " ").title()
                results.append(
                    RawPosting(
                        title=str(job.get("title") or ""),
                        company=company,
                        url=url,
                        snippet=str(job.get("content") or "")[:1200],
                        source="greenhouse",
                        # Greenhouse exposes updated_at, not a verified posted date.
                        provider_date="",
                        location=str((job.get("location") or {}).get("name") or ""),
                    )
                )

        for slug in self.lever:
            payload = self._fetch(f"https://api.lever.co/v0/postings/{slug}?mode=json")
            if not isinstance(payload, list):
                continue
            for job in payload:
                url = str(job.get("hostedUrl") or "")
                if not url:
                    continue
                location = str((job.get("categories") or {}).get("location") or "")
                results.append(
                    RawPosting(
                        title=str(job.get("text") or ""),
                        company=str(job.get("company") or "") or slug.replace("-", " ").title(),
                        url=url,
                        snippet=str(job.get("descriptionPlain") or "")[:1200],
                        source="lever",
                        provider_date=_lever_date(job.get("createdAt", "")),
                        location=location,
                    )
                )
        return results
