#!/usr/bin/env python3
"""Pull IMAP inbox into communications (channel=email).

Cron window: daily 04:00 CST reconcile only (see deploy/onboarding-email-sync.cron).
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TZ_CST = timezone(timedelta(hours=8))
SYNC_WINDOW_ENABLED = os.environ.get("EMAIL_SYNC_WINDOW_ENABLED", "0").strip().lower() in (
    "1",
    "true",
    "yes",
)
SYNC_START_HOUR = int(os.environ.get("EMAIL_SYNC_START_HOUR", "9"))
SYNC_END_HOUR = int(os.environ.get("EMAIL_SYNC_END_HOUR", "21"))


def in_sync_window(now: datetime | None = None) -> bool:
    if not SYNC_WINDOW_ENABLED:
        return True
    now = now or datetime.now(tz=TZ_CST)
    return SYNC_START_HOUR <= now.hour < SYNC_END_HOUR


def main() -> int:
    import email_client

    if not email_client.email_configured():
        print("Email IMAP not configured", file=sys.stderr)
        return 0

    if not in_sync_window():
        now = datetime.now(tz=TZ_CST)
        print(
            f"skip: outside sync window {SYNC_START_HOUR:02d}:00–{SYNC_END_HOUR:02d}:00 CST "
            f"(now {now.strftime('%H:%M')})"
        )
        return 0

    db_path = os.environ.get("DB_PATH", str(ROOT / "data.db"))
    import sqlite3

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    stats = email_client.sync_email_to_board(conn)
    conn.close()
    print(stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
