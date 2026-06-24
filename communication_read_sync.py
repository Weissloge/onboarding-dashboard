"""Read-status sync metadata for communications (email IMAP push)."""
from __future__ import annotations

READ_SYNC_STATUSES = ("synced", "failed", "local_only", "skipped")


def migrate_read_sync_columns(conn) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(communications)")}
    additions = [
        ("read_sync_status", "TEXT DEFAULT ''"),
        ("read_sync_error", "TEXT DEFAULT ''"),
        ("read_synced_at", "TEXT DEFAULT ''"),
    ]
    for name, ddl in additions:
        if name not in cols:
            conn.execute(f"ALTER TABLE communications ADD COLUMN {name} {ddl}")
