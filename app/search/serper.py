"""Serper (Google search) adapter (https://serper.dev)."""

from __future__ import annotations

from datetime import date, timedelta

import requests

from ..config import get_settings
from .base import RawPosting, SearchProvider


def _serper_date_range(lookback_days: int) -> str:
    today = date.today()
    start = today - timedelta(days=lookback_days)
    return (
        f"cdr:1,cd_min:{start.month}/{start.day}/{start.year},"
        f"cd_max:{today.month}/{today.day}/{today.year}"
    )


class SerperProvider(SearchProvider):
    def __init__(self) -> None:
        settings = get_settings()
        super().__init__(name="serper", configured=bool(settings.serper_api_key.strip()))
        self.api_key = settings.serper_api_key.strip()

    def search(self, query: str, lookback_days: int, max_results: int) -> list[RawPosting]:
        if not self.configured:
            return []
        try:
            response = requests.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": self.api_key, "Content-Type": "application/json"},
                json={"q": query, "num": max_results, "tbs": _serper_date_range(lookback_days)},
                timeout=get_settings().search_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            self.warnings.append(f"Serper search failed: {exc}")
            return []

        results: list[RawPosting] = []
        for item in payload.get("organic", []):
            url = str(item.get("link") or "")
            if not url:
                continue
            results.append(
                RawPosting(
                    title=str(item.get("title") or ""),
                    company="",
                    url=url,
                    snippet=str(item.get("snippet") or ""),
                    source="serper",
                    provider_date=str(item.get("date") or ""),
                )
            )
        return results
