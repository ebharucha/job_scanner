"""Tavily web-search adapter (https://tavily.com)."""

from __future__ import annotations

import requests

from ..config import get_settings
from .base import RawPosting, SearchProvider


class TavilyProvider(SearchProvider):
    def __init__(self) -> None:
        settings = get_settings()
        super().__init__(name="tavily", configured=bool(settings.tavily_api_key.strip()))
        self.api_key = settings.tavily_api_key.strip()

    def search(self, query: str, lookback_days: int, max_results: int) -> list[RawPosting]:
        if not self.configured:
            return []
        time_range = "day" if lookback_days <= 1 else "week" if lookback_days <= 7 else "month"
        try:
            response = requests.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": self.api_key,
                    "query": query,
                    "search_depth": "advanced",
                    "topic": "general",
                    "time_range": time_range,
                    "max_results": max_results,
                    "include_raw_content": False,
                },
                timeout=get_settings().search_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            self.warnings.append(f"Tavily search failed: {exc}")
            return []

        results: list[RawPosting] = []
        for item in payload.get("results", []):
            url = str(item.get("url") or "")
            if not url:
                continue
            results.append(
                RawPosting(
                    title=str(item.get("title") or ""),
                    company="",
                    url=url,
                    snippet=str(item.get("content") or ""),
                    source="tavily",
                    provider_date=str(item.get("published_date") or ""),
                )
            )
        return results
