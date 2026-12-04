"""Brave Search API adapter (https://api.search.brave.com)."""

from __future__ import annotations

from datetime import date, timedelta

import requests

from ..config import get_settings
from .base import RawPosting, SearchProvider


def _brave_freshness(lookback_days: int) -> str:
    today = date.today()
    start = today - timedelta(days=lookback_days)
    return f"{start.isoformat()}to{today.isoformat()}"


class BraveProvider(SearchProvider):
    def __init__(self) -> None:
        settings = get_settings()
        super().__init__(name="brave", configured=bool(settings.brave_api_key.strip()))
        self.api_key = settings.brave_api_key.strip()

    def search(self, query: str, lookback_days: int, max_results: int) -> list[RawPosting]:
        if not self.configured:
            return []
        try:
            response = requests.get(
                "https://api.search.brave.com/res/v1/web/search",
                headers={
                    "X-Subscription-Token": self.api_key,
                    "Accept": "application/json",
                },
                params={
                    "q": query,
                    "count": min(max_results, 20),
                    "freshness": _brave_freshness(lookback_days),
                },
                timeout=get_settings().search_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            self.warnings.append(f"Brave search failed: {exc}")
            return []

        results: list[RawPosting] = []
        for item in payload.get("web", {}).get("results", []):
            url = str(item.get("url") or "")
            if not url:
                continue
            results.append(
                RawPosting(
                    title=str(item.get("title") or ""),
                    company="",
                    url=url,
                    snippet=str(item.get("description") or ""),
                    source="brave",
                    provider_date=str(item.get("page_age") or item.get("age") or ""),
                )
            )
        return results
