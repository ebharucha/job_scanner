"""End-to-end orchestration: discover -> verify -> evaluate -> persist."""

from __future__ import annotations

import logging

from . import db
from .config import get_settings
from .llm import evaluate
from .llm.eligibility import graduation_year_from_cv
from .locations import is_target_location
from .search import (
    BoardProvider,
    BraveProvider,
    RawPosting,
    SerperProvider,
    TavilyProvider,
    build_queries,
    canonical_job_key,
    is_same_job,
    normalize_url,
)
from .search.verifier import verify_all

LOGGER = logging.getLogger(__name__)


def _providers() -> tuple[list, list]:
    names = get_settings().enabled_providers
    web = []
    boards = []
    if "tavily" in names:
        web.append(TavilyProvider())
    if "serper" in names:
        web.append(SerperProvider())
    if "brave" in names:
        web.append(BraveProvider())
    if "boards" in names:
        boards.append(BoardProvider())
    return web, boards


def _persist(accepted, run_id: int) -> tuple[int, int]:
    added = 0
    updated = 0
    timestamp = db.utc_now()
    with db.write_conn() as conn:
        for role in accepted:
            key = normalize_url(role.url)
            if not key:
                continue
            canonical = canonical_job_key(role.role_name, role.company, role.location)
            existing = conn.execute(
                "SELECT * FROM roles WHERE url_key = ?", (key,)
            ).fetchone()
            if existing is None and canonical:
                existing = conn.execute(
                    "SELECT * FROM roles WHERE canonical_key = ? ORDER BY id DESC LIMIT 1",
                    (canonical,),
                ).fetchone()
            if existing is None and role.company:
                # Titles and locations drift between aggregators; fall back to a
                # fuzzy job-identity check before inserting a near-duplicate.
                candidates = conn.execute(
                    "SELECT * FROM roles WHERE LOWER(company) LIKE ? ORDER BY id DESC LIMIT 40",
                    (f"%{role.company.split()[0].lower()}%",),
                ).fetchall()
                for candidate in candidates:
                    if is_same_job(
                        role.role_name,
                        role.company,
                        role.location,
                        candidate["role_name"],
                        candidate["company"],
                        candidate["location"],
                    ):
                        existing = candidate
                        break

            posted_date = role.verified.posted_date.isoformat() if role.verified.posted_date else None
            target_region = 1 if is_target_location(role.location) else 0
            if existing:
                # Preserve user edits; refresh evidence/score and dedupe by canonical identity.
                keep_url = existing["url"]
                keep_url_key = existing["url_key"]
                # Prefer a canonical ATS/company URL over aggregator reposts when the existing one is generic.
                if "internships.com" in keep_url or "jobleads.com" in keep_url or "linkedin.com/jobs/view" in keep_url:
                    keep_url, keep_url_key = role.url, key
                conn.execute(
                    """UPDATE roles SET
                        url_key=?, canonical_key=?, role_name=?, company=?, posted_text=?, posted_date=?,
                        location=?, url=?, match_rank=?, match_reason=?, category=?,
                        target_region=?, last_seen_at=?, run_id=?
                       WHERE id=?""",
                    (
                        keep_url_key,
                        canonical,
                        role.role_name,
                        role.company,
                        role.posted_text,
                        posted_date,
                        role.location,
                        keep_url,
                        max(int(existing["match_rank"]), role.match_rank),
                        role.reason if role.match_rank >= int(existing["match_rank"]) else existing["match_reason"],
                        role.category,
                        target_region,
                        timestamp,
                        run_id,
                        existing["id"],
                    ),
                )
                updated += 1
            else:
                conn.execute(
                    """INSERT INTO roles (
                        url_key, canonical_key, role_name, company, posted_text, posted_date, location,
                        url, match_rank, match_reason, category, target_region, is_relevant, notes,
                        first_seen_at, last_seen_at, run_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, '', ?, ?, ?)""",
                    (
                        key, canonical, role.role_name, role.company, role.posted_text, posted_date,
                        role.location, role.url, role.match_rank, role.reason, role.category,
                        target_region, timestamp, timestamp, run_id,
                    ),
                )
                added += 1
    return added, updated


def execute(run_id: int) -> None:
    settings = get_settings()
    run = db.get_run(run_id)
    if run is None:
        raise RuntimeError(f"Search run {run_id} was not found.")

    cv = db.get_cv()
    if cv is None or not cv["raw_text"].strip():
        raise RuntimeError("Upload a CV before running an internship search.")

    web_providers, board_providers = _providers()
    if not web_providers and not board_providers:
        raise RuntimeError(
            "No live job source is configured. Add TAVILY_API_KEY, SERPER_API_KEY, "
            "BRAVE_API_KEY, or Greenhouse/Lever board names to .env, then restart the app."
        )

    queries = build_queries(run["keywords"], graduation_year_from_cv(cv["raw_text"]))
    raw_postings: list[RawPosting] = []
    for provider in web_providers:
        for query in queries:
            raw_postings.extend(
                provider.search(query, run["lookback_days"], settings.max_results_per_query)
            )
    for provider in board_providers:
        raw_postings.extend(
            provider.search("", run["lookback_days"], settings.max_results_per_query)
        )
    for provider in web_providers + board_providers:
        for warning in provider.warnings:
            LOGGER.warning("%s", warning)

    unique_raw: dict[str, RawPosting] = {}
    for posting in raw_postings:
        key = normalize_url(posting.url)
        if key and key not in unique_raw:
            unique_raw[key] = posting

    db.update_run(run_id, found_count=len(unique_raw))
    if not unique_raw:
        db.update_run(run_id, skipped_count=0, finished=True, status="completed")
        return

    candidates = verify_all(list(unique_raw.values()), run["lookback_days"])
    if not candidates:
        db.update_run(
            run_id,
            skipped_count=len(unique_raw),
            finished=True,
            status="completed",
        )
        return

    accepted, rejected = evaluate(cv["raw_text"], candidates)

    # The dashboard highlights only USA and Singapore opportunities. Keep other
    # locations out of the visible results and count them as skipped.
    target_roles = [role for role in accepted if is_target_location(role.location)]
    rejected += len(accepted) - len(target_roles)
    added, updated = _persist(target_roles, run_id)
    db.update_run(
        run_id,
        found_count=len(unique_raw),
        added_count=added,
        skipped_count=max(0, len(unique_raw) - added) + rejected,
        finished=True,
        status="completed",
    )
    LOGGER.info(
        "Search %s: %s raw, %s verified, %s accepted (%s new, %s refreshed), %s rejected",
        run_id, len(unique_raw), len(candidates), len(accepted), added, updated, rejected,
    )
