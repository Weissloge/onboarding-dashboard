"""Intel list lifecycle: listed_at window, read hide, purge, KB promote removal.

Rules (defaults):
- listed_at: when the item entered the intel list (set on first insert).
- Unread: visible until listed_at + LIST_DAYS (default 7).
- Read: hidden from default view after READ_HIDE_DAYS (default 1) from read_at;
  optional archive view shows read items from T+READ_HIDE through T+LIST_DAYS.
- All items purged from DB at listed_at + LIST_DAYS (read or unread).
- Promoted to knowledge base: removed from intel immediately (see knowledge_client).
"""
from __future__ import annotations

import os
import sqlite3
from typing import Any

DEFAULT_LIST_DAYS = 7
DEFAULT_READ_HIDE_DAYS = 1

LISTED_AT_SQL = (
    "datetime(COALESCE(NULLIF(listed_at,''), NULLIF(fetched_at,''), created_at))"
)


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, default)))
    except (TypeError, ValueError):
        return default


def list_days() -> int:
    """Max days an item stays in intel (listed_at window). INTEL_RETENTION_DAYS alias."""
    if os.environ.get("INTEL_LIST_DAYS", "").strip():
        return _env_int("INTEL_LIST_DAYS", DEFAULT_LIST_DAYS)
    return _env_int("INTEL_RETENTION_DAYS", DEFAULT_LIST_DAYS)


def read_hide_days() -> int:
    return _env_int("INTEL_READ_HIDE_DAYS", DEFAULT_READ_HIDE_DAYS)


def retention_days() -> int:
    """Backward-compatible alias for ingest/sync skills (same as list window)."""
    return list_days()


def listed_within_sql(*, prefix: str = " AND ") -> tuple[str, list[Any]]:
    days = list_days()
    return (
        f"{prefix}{LISTED_AT_SQL} >= datetime('now', ?)",
        [f"-{days} days"],
    )


def list_view_sql(view: str = "default") -> tuple[str, list[Any]]:
    """SQL fragment for GET /api/intel list filtering.

    view=default — unread + read within read_hide window
    view=archive — read, past read_hide, still within list window
    view=all — everything still in DB within list window (admin/debug)
    """
    clause, params = listed_within_sql(prefix=" AND ")
    hide = read_hide_days()
    v = (view or "default").strip().lower()

    if v == "all":
        return clause, params

    if v == "archive":
        extra = (
            " AND read_status='read' AND read_at != ''"
            f" AND datetime(read_at) < datetime('now', ?)"
        )
        return clause + extra, params + [f"-{hide} days"]

    # default
    extra = (
        " AND (read_status='unread'"
        " OR (read_status='read' AND read_at != ''"
        f" AND datetime(read_at) >= datetime('now', ?))"
        " OR (read_status='read' AND (read_at IS NULL OR read_at='')))"
    )
    return clause + extra, params + [f"-{hide} days"]


def retention_sql_clause(*, column: str = "fetched_at") -> tuple[str, list[Any]]:
    """Items still in intel list window (for sync/resummarize context)."""
    _ = column  # legacy param; list window uses listed_at
    return listed_within_sql(prefix=" AND ")


def purge_expired_intel(conn: sqlite3.Connection) -> dict[str, int]:
    """Remove items past list window (read or unread)."""
    days = list_days()
    cur = conn.execute(
        f"""
        DELETE FROM intel_items
        WHERE {LISTED_AT_SQL} < datetime('now', ?)
        """,
        (f"-{days} days",),
    )
    conn.commit()
    return {
        "purged": cur.rowcount,
        "retention_days": days,
        "list_days": days,
        "read_hide_days": read_hide_days(),
    }


def purge_stale_unread(conn: sqlite3.Connection) -> int:
    return purge_expired_intel(conn)["purged"]


def retention_policy() -> dict[str, int]:
    return {
        "list_days": list_days(),
        "read_hide_days": read_hide_days(),
        "retention_days": list_days(),
    }
