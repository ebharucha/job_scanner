"""FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .config import get_settings
from .models import HealthInfo
from .routers import cv, roles, search, settings

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="Internship Matcher",
    description="Live internship discovery, CV-based scoring, and local tracking.",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(cv.router)
app.include_router(settings.router)
app.include_router(search.router)
app.include_router(roles.router)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/api/health", response_model=HealthInfo)
def health() -> HealthInfo:
    config = get_settings()
    cv_row = db.get_cv()
    return HealthInfo(
        status="ok",
        database=str(config.db_path),
        providers=config.enabled_providers,
        llm_model=config.llm_model,
        has_cv=cv_row is not None,
    )


@app.get("/")
def dashboard() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=500, content={"detail": f"Internal error: {exc}"})
