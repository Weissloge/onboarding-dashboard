#!/usr/bin/env python3
"""Backfill intel item titles to `{brand} - {summary}` format."""
from __future__ import annotations

import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main() -> int:
    import intel_retention
    import intel_summarize

    db = os.environ.get("DB_PATH", os.path.join(ROOT, "data.db"))
    conn = sqlite3.connect(db, timeout=30.0)
    conn.row_factory = sqlite3.Row
    clause, params = intel_retention.retention_sql_clause()
    rows = conn.execute("SELECT * FROM intel_items WHERE 1=1" + clause, params).fetchall()
    updated = 0
    for row in rows:
        item = dict(row)
        new_title = intel_summarize.normalize_intel_title(
            item.get("title") or "",
            item.get("summary") or "",
            item.get("source_name") or "",
        )
        new_summary = intel_summarize.fix_brand_terms(item.get("summary") or "")
        if new_title == (item.get("title") or "") and new_summary == (item.get("summary") or ""):
            continue
        conn.execute(
            """
            UPDATE intel_items
            SET title=?, summary=?, updated_at=datetime('now')
            WHERE id=?
            """,
            (new_title, new_summary, item["id"]),
        )
        updated += 1
    conn.commit()
    conn.close()
    print(f"updated {updated} / {len(rows)} items")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
