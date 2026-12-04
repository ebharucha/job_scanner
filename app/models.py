"""Request and response schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class CVInfo(BaseModel):
    has_cv: bool
    filename: str | None = None
    updated_at: str | None = None
    char_count: int = 0


class SettingsInfo(BaseModel):
    lookback_days: int
    keywords: str


class SettingsUpdate(BaseModel):
    lookback_days: int = Field(default=7, ge=1, le=30)
    keywords: str = Field(default="", max_length=1000)


class SearchStarted(BaseModel):
    job_id: int
    status: str = "queued"


class JobStatus(BaseModel):
    id: int
    status: str
    started_at: str
    finished_at: str | None = None
    lookback_days: int
    keywords: str
    found_count: int = 0
    added_count: int = 0
    skipped_count: int = 0
    error: str | None = None


class RoleOut(BaseModel):
    id: int
    role_name: str
    company: str
    posted_text: str
    location: str
    url: str
    match_rank: int
    match_reason: str
    category: Literal["engineering", "non_engineering"]
    is_relevant: bool
    target_region: bool
    region_label: str
    notes: str
    posted_date: str | None = None
    first_seen_at: str
    last_seen_at: str


class RolePatch(BaseModel):
    is_relevant: bool | None = None
    notes: str | None = Field(default=None, max_length=10000)


class RolesResponse(BaseModel):
    roles: list[RoleOut]
    counts: dict[str, int]


class HealthInfo(BaseModel):
    status: str
    database: str
    providers: list[str]
    llm_model: str
    has_cv: bool
