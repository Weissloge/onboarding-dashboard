#!/usr/bin/env python3
"""Intel sync v3 — invoke Hermes onboarding-intel-sync only."""
from __future__ import annotations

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
    import intel_client

    db = os.environ.get("DB_PATH", os.path.join(ROOT, "data.db"))
    import sqlite3

    conn = sqlite3.connect(db, timeout=30.0)
    conn.execute("PRAGMA busy_timeout=30000")

    stats = intel_client.sync_intel_sources(conn)
    conn.close()

    print(json.dumps(stats, ensure_ascii=False))
    return 0 if stats.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
