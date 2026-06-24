#!/usr/bin/env python3
"""Backfill empty intel_items.source_name from external_id / intel_sources."""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import intel_client
import intel_enrich


def main() -> int:
    db = os.environ.get("DB_PATH", os.path.join(ROOT, "data.db"))
    import sqlite3

    conn = sqlite3.connect(db, timeout=30.0)
    conn.execute("PRAGMA busy_timeout=30000")
    try:
        intel_client.ensure_intel_tables(conn)
        stats = intel_enrich.backfill_item_sources(conn)
        print(stats)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
