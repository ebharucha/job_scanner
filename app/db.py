"""SQLite persistence layer."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

from .config import get_settings
from .locations import is_target_location, region_label

_write_lock = threading.Lock()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    settings = get_settings()
    path: Path = settings.db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def write_conn() -> Iterator[sqlite3.Connection]:
    """Serialise writes so a background search cannot race UI edits."""
    with _write_lock, get_conn() as conn:
        yield conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS cv_document (
  id         INTEGER PRIMARY KEY CHECK (id = 1),
  filename   TEXT NOT NULL,
  raw_text   TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
  id            INTEGER PRIMARY KEY CHECK (id = 1),
  lookback_days INTEGER NOT NULL DEFAULT 7 CHECK (lookback_days BETWEEN 1 AND 30),
  keywords      TEXT NOT NULL DEFAULT '',
  updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS search_runs (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at    TEXT NOT NULL,
  finished_at   TEXT,
  status        TEXT NOT NULL,
  lookback_days INTEGER NOT NULL,
  keywords      TEXT NOT NULL,
  found_count   INTEGER NOT NULL DEFAULT 0,
  added_count   INTEGER NOT NULL DEFAULT 0,
  skipped_count INTEGER NOT NULL DEFAULT 0,
  error         TEXT
);

CREATE TABLE IF NOT EXISTS roles (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  url_key       TEXT NOT NULL UNIQUE,
  canonical_key TEXT NOT NULL DEFAULT '',
  role_name     TEXT NOT NULL,
  company       TEXT NOT NULL,
  posted_text   TEXT NOT NULL,
  posted_date   TEXT,
  location      TEXT NOT NULL,
  url           TEXT NOT NULL,
  match_rank    INTEGER NOT NULL CHECK (match_rank BETWEEN 1 AND 10),
  match_reason  TEXT NOT NULL,
  category      TEXT NOT NULL CHECK (category IN ('engineering', 'non_engineering')),
  target_region INTEGER NOT NULL DEFAULT 0,
  is_relevant   INTEGER NOT NULL DEFAULT 1,
  notes         TEXT NOT NULL DEFAULT '',
  first_seen_at TEXT NOT NULL,
  last_seen_at  TEXT NOT NULL,
  run_id        INTEGER REFERENCES search_runs(id)
);

CREATE INDEX IF NOT EXISTS idx_roles_view
  ON roles(category, is_relevant, match_rank DESC);

CREATE INDEX IF NOT EXISTS idx_runs_started
  ON search_runs(started_at DESC);
"""


def init_db() -> None:
    from .search.base import (
        canonical_job_key,
        clean_role_title,
        is_generic_job_url,
        is_generic_listing,
        is_job_posting_url,
    )

    with write_conn() as conn:
        conn.executescript(SCHEMA)
        columns = {row[1] for row in conn.execute("PRAGMA table_info(roles)")}
        if "target_region" not in columns:
            conn.execute(
                "ALTER TABLE roles ADD COLUMN target_region INTEGER NOT NULL DEFAULT 0"
            )
        if "canonical_key" not in columns:
            conn.execute(
                "ALTER TABLE roles ADD COLUMN canonical_key TEXT NOT NULL DEFAULT ''"
            )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_roles_canonical ON roles(canonical_key)"
        )
        for row in conn.execute(
            "SELECT id, location, role_name, company FROM roles"
        ).fetchall():
            target = 1 if is_target_location(row["location"]) else 0
            title = clean_role_title(row["role_name"], row["company"], row["location"])
            ckey = canonical_job_key(title, row["company"], row["location"])
            conn.execute(
                "UPDATE roles SET role_name = ?, target_region = ?, canonical_key = ? "
                "WHERE id = ?",
                (title, target, ckey, row["id"]),
            )
        _merge_duplicate_roles(conn)
        for row in conn.execute(
            "SELECT id, role_name, notes FROM roles"
        ).fetchall():
            if not is_generic_listing(row["role_name"]):
                continue
            note = "Generic browse/program page, not one specific role; hidden by selection filter."
            existing_note = (row["notes"] or "").strip()
            merged = existing_note if note in existing_note else (
                existing_note + "\n" + note
            ).strip()
            conn.execute(
                "UPDATE roles SET is_relevant = 0, notes = ? WHERE id = ?",
                (merged, row["id"]),
            )
        for row in conn.execute(
            "SELECT id, url, notes FROM roles WHERE is_relevant = 1"
        ).fetchall():
            if is_job_posting_url(row["url"]) and not is_generic_job_url(row["url"]):
                continue
            note = "Not a specific live job posting URL; hidden by selection filter."
            existing_note = (row["notes"] or "").strip()
            merged = existing_note if note in existing_note else (
                existing_note + "\n" + note
            ).strip()
            conn.execute(
                "UPDATE roles SET is_relevant = 0, notes = ? WHERE id = ?",
                (merged, row["id"]),
            )
        conn.execute(
            "INSERT OR IGNORE INTO settings (id, lookback_days, keywords, updated_at) "
            "VALUES (1, 7, '', ?)",
            (utc_now(),),
        )


def _merge_duplicate_roles(conn: sqlite3.Connection) -> None:
    """Hide same-job reposts, keeping the best-evidenced row and merging notes."""
    rows = conn.execute("SELECT * FROM roles ORDER BY id").fetchall()
    groups: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        key = row["canonical_key"]
        if key:
            groups.setdefault(key, []).append(row)
    for group in groups.values():
        if len(group) < 2:
            continue
        keep = max(
            group,
            key=lambda row: (
                row["posted_date"] is not None,
                row["match_rank"],
                row["posted_date"] or "",
                -row["id"],
            ),
        )
        notes = [row["notes"].strip() for row in group if row["notes"].strip()]
        merged_notes = "\n".join(dict.fromkeys(notes))
        conn.execute(
            "UPDATE roles SET is_relevant = ?, notes = ? WHERE id = ?",
            (
                1 if any(row["is_relevant"] for row in group) else 0,
                merged_notes,
                keep["id"],
            ),
        )
        for row in group:
            if row["id"] == keep["id"]:
                continue
            duplicate_note = (
                f"Duplicate of role #{keep['id']} (same company/title/location); "
                "hidden by identity merge."
            )
            existing_note = row["notes"].strip()
            note = existing_note if duplicate_note in existing_note else (
                existing_note + "\n" + duplicate_note
            ).strip()
            conn.execute(
                "UPDATE roles SET is_relevant = 0, notes = ? WHERE id = ?",
                (note, row["id"]),
            )


def get_cv() -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute("SELECT * FROM cv_document WHERE id = 1").fetchone()


def save_cv(filename: str, raw_text: str) -> sqlite3.Row:
    timestamp = utc_now()
    with write_conn() as conn:
        conn.execute(
            "INSERT INTO cv_document (id, filename, raw_text, updated_at) VALUES (1, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET filename=excluded.filename, "
            "raw_text=excluded.raw_text, updated_at=excluded.updated_at",
            (filename, raw_text, timestamp),
        )
        return conn.execute("SELECT * FROM cv_document WHERE id = 1").fetchone()


def get_settings_row() -> sqlite3.Row:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
        if row is None:  # defensive: init_db normally creates it
            conn.execute(
                "INSERT INTO settings (id, lookback_days, keywords, updated_at) "
                "VALUES (1, 7, '', ?)",
                (utc_now(),),
            )
            row = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
        return row


def save_settings(lookback_days: int, keywords: str) -> sqlite3.Row:
    with write_conn() as conn:
        conn.execute(
            "UPDATE settings SET lookback_days=?, keywords=?, updated_at=? WHERE id=1",
            (lookback_days, keywords.strip(), utc_now()),
        )
        return conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()


def create_run(lookback_days: int, keywords: str) -> int:
    with write_conn() as conn:
        cursor = conn.execute(
            "INSERT INTO search_runs (started_at, status, lookback_days, keywords) "
            "VALUES (?, 'queued', ?, ?)",
            (utc_now(), lookback_days, keywords.strip()),
        )
        return int(cursor.lastrowid)


def update_run(
    run_id: int,
    *,
    status: str | None = None,
    finished: bool = False,
    found_count: int | None = None,
    added_count: int | None = None,
    skipped_count: int | None = None,
    error: str | None = None,
) -> None:
    fields: list[str] = []
    values: list[object] = []
    for column, value in (
        ("status", status),
        ("found_count", found_count),
        ("added_count", added_count),
        ("skipped_count", skipped_count),
        ("error", error),
    ):
        if value is not None:
            fields.append(f"{column} = ?")
            values.append(value)
    if finished:
        fields.append("finished_at = ?")
        values.append(utc_now())
    if not fields:
        return
    values.append(run_id)
    with write_conn() as conn:
        conn.execute(f"UPDATE search_runs SET {', '.join(fields)} WHERE id = ?", values)


def get_run(run_id: int) -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute("SELECT * FROM search_runs WHERE id = ?", (run_id,)).fetchone()


def latest_run() -> sqlite3.Row | None:
    with get_conn() as conn:
        return conn.execute(
            "SELECT * FROM search_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()


def _lookback_cutoff() -> str:
    row = get_settings_row()
    days = int(row["lookback_days"] or 7)
    return (date.today() - timedelta(days=days)).isoformat()


def _relative_days(value: str) -> str:
    try:
        posted = date.fromisoformat(value[:10])
    except (TypeError, ValueError):
        return value
    days = max(0, (date.today() - posted).days)
    unit = "day" if days == 1 else "days"
    return f"{posted.isoformat()} ({days} {unit} ago)"


def list_roles(
    category: str = "all",
    show_hidden: bool = False,
    sort: str = "rank_desc",
    target_only: bool = True,
) -> list[dict]:
    clauses: list[str] = ["(posted_date IS NULL OR posted_date >= ?)"]
    params: list[object] = [_lookback_cutoff()]
    if category in ("engineering", "non_engineering"):
        clauses.append("category = ?")
        params.append(category)
    if not show_hidden:
        clauses.append("is_relevant = 1")
    if target_only:
        clauses.append("target_region = 1")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order = (
        "posted_date DESC, match_rank DESC"
        if sort == "posted_desc"
        else "match_rank DESC, id DESC"
    )
    with get_conn() as conn:
        rows = conn.execute(f"SELECT * FROM roles {where} ORDER BY {order}", params).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["region_label"] = region_label(item["location"])
        if item.get("posted_date"):
            item["posted_text"] = _relative_days(item["posted_date"])
        result.append(item)
    return result


def find_role_by_identity(
    url_key: str, canonical_key: str, role_name: str = "", company: str = "", location: str = ""
) -> sqlite3.Row | None:
    """Find an existing role by exact URL or by canonical/fuzzy identity."""
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM roles WHERE url_key = ?", (url_key,)).fetchone()
        if row is not None:
            return row
        if canonical_key:
            row = conn.execute(
                "SELECT * FROM roles WHERE canonical_key = ? ORDER BY id DESC LIMIT 1",
                (canonical_key,),
            ).fetchone()
            if row is not None:
                return row
        if role_name and company:
            from .search.base import is_same_job

            candidates = conn.execute(
                "SELECT * FROM roles WHERE LOWER(company) LIKE ? ORDER BY id DESC LIMIT 40",
                (f"%{company.split()[0].lower()}%",),
            ).fetchall()
            for candidate in candidates:
                if is_same_job(role_name, company, location, candidate["role_name"], candidate["company"], candidate["location"]):
                    return candidate
    return None


def patch_role(role_id: int, is_relevant: bool | None, notes: str | None) -> dict | None:
    fields: list[str] = []
    values: list[object] = []
    if is_relevant is not None:
        fields.append("is_relevant = ?")
        values.append(1 if is_relevant else 0)
    if notes is not None:
        fields.append("notes = ?")
        values.append(notes)
    if not fields:
        return None
    values.append(role_id)
    with write_conn() as conn:
        conn.execute(f"UPDATE roles SET {', '.join(fields)} WHERE id = ?", values)
        row = conn.execute("SELECT * FROM roles WHERE id = ?", (role_id,)).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["region_label"] = region_label(result["location"])
    return result


def role_counts(target_only: bool = True) -> dict[str, int]:
    clauses = ["(posted_date IS NULL OR posted_date >= ?)"]
    params: list[object] = [_lookback_cutoff()]
    if target_only:
        clauses.append("target_region = 1")
    where = f"WHERE {' AND '.join(clauses)}"
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT category, is_relevant, COUNT(*) AS n FROM roles {where} "
            "GROUP BY category, is_relevant",
            params,
        ).fetchall()
    counts = {
        "engineering": 0,
        "non_engineering": 0,
        "engineering_hidden": 0,
        "non_engineering_hidden": 0,
        "hidden": 0,
    }
    for row in rows:
        key = row["category"]
        if row["is_relevant"]:
            counts[key] += row["n"]
        else:
            counts[f"{key}_hidden"] += row["n"]
            counts["hidden"] += row["n"]
    return counts
