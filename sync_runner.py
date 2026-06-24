"""Background sync jobs — Feishu IM and email run independently (separate threads + DB)."""
from __future__ import annotations

import logging
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Optional

logger = logging.getLogger("onboarding.sync_runner")


@dataclass
class SyncJobState:
    running: bool = False
    result: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    started_at: Optional[float] = None
    finished_at: Optional[float] = None


_jobs: dict[str, SyncJobState] = {
    "email": SyncJobState(),
    "feishu_im": SyncJobState(),
    "feishu_docs": SyncJobState(),
}
_meta_lock = threading.Lock()


def _set_running(channel: str) -> bool:
    with _meta_lock:
        job = _jobs[channel]
        if job.running:
            return False
        job.running = True
        job.result = None
        job.error = None
        job.started_at = time.time()
        job.finished_at = None
        return True


def _finish(channel: str, *, result: Optional[dict] = None, error: Optional[str] = None) -> None:
    with _meta_lock:
        job = _jobs[channel]
        job.running = False
        job.result = result
        job.error = error
        job.finished_at = time.time()


def get_status(channel: str) -> dict[str, Any]:
    with _meta_lock:
        job = _jobs.get(channel)
        if not job:
            return {"channel": channel, "error": "unknown channel"}
        out: dict[str, Any] = {
            "channel": channel,
            "running": job.running,
            "started_at": job.started_at,
            "finished_at": job.finished_at,
        }
        if job.error:
            out["error"] = job.error
        if job.result is not None:
            out["result"] = job.result
        return out


def _run_email(db_path: str) -> None:
    try:
        import email_client

        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
        stats = email_client.sync_email_to_board(conn)
        conn.close()
        _finish("email", result=stats)
    except Exception as e:
        logger.exception("background email sync failed")
        _finish("email", error=str(e))


def _run_feishu_im(db_path: str) -> None:
    try:
        import feishu_client
        import feishu_im_client

        if not feishu_client.feishu_configured():
            _finish("feishu_im", error="Feishu user OAuth not configured")
            return
        token = feishu_client.get_user_access_token()
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        stats = feishu_im_client.sync_feishu_im_to_board(conn, token)
        conn.close()
        _finish("feishu_im", result=stats)
    except Exception as e:
        logger.exception("background feishu im sync failed")
        _finish("feishu_im", error=str(e))


def _run_feishu_docs(db_path: str, *, reconcile: bool = False) -> None:
    try:
        import feishu_client
        import feishu_doc_client

        if not feishu_client.feishu_configured():
            _finish("feishu_docs", error="Feishu user OAuth not configured")
            return
        token = feishu_client.get_user_access_token()
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        stats = feishu_doc_client.sync_feishu_docs_to_kb(
            conn, token, reconcile=reconcile
        )
        conn.close()
        _finish("feishu_docs", result=stats)
    except Exception as e:
        logger.exception("background feishu docs sync failed")
        _finish("feishu_docs", error=str(e))


def start_feishu_docs_sync(db_path: str, *, reconcile: bool = False) -> dict[str, Any]:
    if not _set_running("feishu_docs"):
        return {"status": "already_running", **get_status("feishu_docs")}

    def _target() -> None:
        _run_feishu_docs(db_path, reconcile=reconcile)

    threading.Thread(
        target=_target, daemon=True, name="sync-feishu-docs"
    ).start()
    return {"status": "started", "channel": "feishu_docs"}


def run_feishu_docs_sync_blocking(db_path: str, *, reconcile: bool = False) -> dict[str, Any]:
    _run_feishu_docs(db_path, reconcile=reconcile)
    return get_status("feishu_docs")


def start_email_sync(db_path: str) -> dict[str, Any]:
    if not _set_running("email"):
        return {"status": "already_running", **get_status("email")}
    threading.Thread(target=_run_email, args=(db_path,), daemon=True, name="sync-email").start()
    return {"status": "started", "channel": "email"}


def start_feishu_im_sync(db_path: str) -> dict[str, Any]:
    if not _set_running("feishu_im"):
        return {"status": "already_running", **get_status("feishu_im")}
    threading.Thread(
        target=_run_feishu_im, args=(db_path,), daemon=True, name="sync-feishu-im"
    ).start()
    return {"status": "started", "channel": "feishu_im"}


def run_email_sync_blocking(db_path: str) -> dict[str, Any]:
    _run_email(db_path)
    return get_status("email")


def run_feishu_im_sync_blocking(db_path: str) -> dict[str, Any]:
    _run_feishu_im(db_path)
    return get_status("feishu_im")
