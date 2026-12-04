"""CV upload endpoint."""

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, UploadFile

from .. import db
from ..cv_parser import CVParseError, parse_cv
from ..models import CVInfo

router = APIRouter(prefix="/api", tags=["cv"])


@router.get("/cv", response_model=CVInfo)
def read_cv() -> CVInfo:
    row = db.get_cv()
    if row is None:
        return CVInfo(has_cv=False)
    return CVInfo(
        has_cv=True,
        filename=row["filename"],
        updated_at=row["updated_at"],
        char_count=len(row["raw_text"]),
    )


@router.post("/cv", response_model=CVInfo)
async def upload_cv(file: UploadFile = File(...)) -> CVInfo:
    data = await file.read()
    try:
        text = parse_cv(file.filename or "upload", data)
    except CVParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    row = db.save_cv(file.filename or "cv", text)
    return CVInfo(
        has_cv=True,
        filename=row["filename"],
        updated_at=row["updated_at"],
        char_count=len(row["raw_text"]),
    )
