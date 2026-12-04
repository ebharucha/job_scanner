"""Manual search trigger and job-status endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import db, jobs
from ..models import JobStatus, SearchStarted

router = APIRouter(prefix="/api", tags=["search"])


def _as_job_status(row) -> JobStatus:
    return JobStatus(
        id=row["id"],
        status=row["status"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        lookback_days=row["lookback_days"],
        keywords=row["keywords"],
        found_count=row["found_count"],
        added_count=row["added_count"],
        skipped_count=row["skipped_count"],
        error=row["error"],
    )


@router.post("/search", response_model=SearchStarted)
def start_search() -> SearchStarted:
    cv = db.get_cv()
    if cv is None or not cv["raw_text"].strip():
        raise HTTPException(status_code=400, detail="Upload a CV before running a search.")
    settings = db.get_settings_row()
    if jobs.is_busy():
        raise HTTPException(status_code=409, detail="A search is already running.")
    run_id = db.create_run(settings["lookback_days"], settings["keywords"])
    try:
        jobs.submit(run_id)
    except jobs.SearchBusyError as exc:
        db.update_run(run_id, status="failed", error=str(exc), finished=True)
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return SearchStarted(job_id=run_id)


@router.get("/search/status", response_model=JobStatus | None)
def search_status() -> JobStatus | None:
    row = db.latest_run()
    return _as_job_status(row) if row else None


@router.get("/search/jobs/{job_id}", response_model=JobStatus)
def job_status(job_id: int) -> JobStatus:
    row = db.get_run(job_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Search job not found.")
    return _as_job_status(row)
