"""Single-worker background job runner for manual searches."""

from __future__ import annotations

import threading
from concurrent.futures import Future, ThreadPoolExecutor

from . import db, pipeline


class SearchBusyError(RuntimeError):
    """Raised when another search is already running."""


_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="internship-search")
_lock = threading.Lock()
_active_run: int | None = None


def is_busy() -> bool:
    with _lock:
        return _active_run is not None


def _clear(run_id: int, _future: Future) -> None:
    global _active_run
    with _lock:
        if _active_run == run_id:
            _active_run = None


def _runner(run_id: int) -> None:
    db.update_run(run_id, status="running")
    try:
        pipeline.execute(run_id)
    except Exception as exc:
        db.update_run(
            run_id,
            status="failed",
            error=str(exc) or exc.__class__.__name__,
            finished=True,
        )


def submit(run_id: int) -> None:
    global _active_run
    with _lock:
        if _active_run is not None:
            raise SearchBusyError("A search is already running. Please wait for it to finish.")
        _active_run = run_id
    future = _executor.submit(_runner, run_id)
    future.add_done_callback(lambda done: _clear(run_id, done))
