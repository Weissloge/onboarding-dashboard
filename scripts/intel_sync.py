#!/usr/bin/env python3
"""Intel sync entry — delegates to intel_client (agent or script per INTEL_SYNC_MODE)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import intel_client


def main() -> int:
    db = os.environ.get("DB", os.environ.get("DB_PATH", os.path.join(ROOT, "data.db")))
    import sqlite3

    conn = sqlite3.connect(db, timeout=30.0)
    conn.execute("PRAGMA busy_timeout=30000")
    stats = intel_client.sync_intel_sources(conn)
    conn.close()
    print(stats)
    ok = stats.get("ok", True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
