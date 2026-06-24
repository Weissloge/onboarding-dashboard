#!/usr/bin/env python3
"""Re-run Chinese summarization for intel items."""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _load_env() -> None:
    env_path = os.path.join(ROOT, ".env")
    if not os.path.isfile(env_path):
        return
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


def main() -> int:
    _load_env()
    parser = argparse.ArgumentParser(description="Refresh intel item summaries via Hermes")
    parser.add_argument(
        "--unread",
        action="store_true",
        help="Force re-summarize all unread items in list window",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Count targets only, do not call Hermes or update DB",
    )
    args = parser.parse_args()

    import sqlite3

    import intel_hermes
    import intel_summarize

    db = os.environ.get("DB_PATH", os.path.join(ROOT, "data.db"))
    conn = sqlite3.connect(db, timeout=30.0)
    conn.execute("PRAGMA busy_timeout=30000")
    try:
        if args.unread:
            stats = intel_summarize.resummarize_unread_items(conn, dry_run=args.dry_run)
        else:
            stats = intel_hermes.resummarize_stale_items(conn)
    finally:
        conn.close()
    print(json.dumps(stats, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
