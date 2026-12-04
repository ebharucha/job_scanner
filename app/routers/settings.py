"""Search preference endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from .. import db
from ..models import SettingsInfo, SettingsUpdate

router = APIRouter(prefix="/api", tags=["settings"])


@router.get("/settings", response_model=SettingsInfo)
def read_settings() -> SettingsInfo:
    row = db.get_settings_row()
    return SettingsInfo(lookback_days=row["lookback_days"], keywords=row["keywords"])


@router.put("/settings", response_model=SettingsInfo)
def update_settings(payload: SettingsUpdate) -> SettingsInfo:
    row = db.save_settings(payload.lookback_days, payload.keywords)
    return SettingsInfo(lookback_days=row["lookback_days"], keywords=row["keywords"])
