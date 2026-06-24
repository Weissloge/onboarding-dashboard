"""Persistent sync watermarks (IMAP UID, last reconcile time, etc.)."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone, timedelta

TZ_CST = timezone(timedelta(hours=8))


def ensure_sync_state_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS sync_state (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT ''
        )
        """
    )


def get_sync_state(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    ensure_sync_state_table(conn)
    row = conn.execute("SELECT value FROM sync_state WHERE key=?", (key,)).fetchone()
    return (row[0] if row else default) or default


def set_sync_state(conn: sqlite3.Connection, key: str, value: str) -> None:
    ensure_sync_state_table(conn)
    now = datetime.now(tz=TZ_CST).isoformat()
    conn.execute(
        """
        INSERT INTO sync_state(key, value, updated_at) VALUES (?,?,?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
        """,
        (key, value, now),
    )


def touch_sync_state(conn: sqlite3.Connection, key: str) -> None:
    set_sync_state(conn, key, datetime.now(tz=TZ_CST).isoformat())
