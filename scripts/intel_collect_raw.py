#!/usr/bin/env python3
"""Collect raw intel candidates for Hermes agent curation (no DB insert)."""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main() -> int:
    import intel_bilibili
    import intel_sources_catalog

    db = os.environ.get("DB_PATH", os.path.join(ROOT, "data.db"))
    import sqlite3

    conn = sqlite3.connect(db, timeout=30.0)
    conn.execute("PRAGMA busy_timeout=30000")
    intel_sources_catalog.ensure_recommended_sources(conn)
    intel_bilibili.ensure_default_sources(conn)

    candidates = intel_bilibili.collect_new_candidates(conn)
    conn.close()

    out_path = os.environ.get("INTEL_RAW_OUT", "/tmp/intel_raw_candidates.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(candidates, f, ensure_ascii=False, indent=2)
    print(json.dumps({"candidates": len(candidates), "output": out_path}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
