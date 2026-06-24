#!/usr/bin/env python3
"""Refresh demo communication test data (dev / acceptance)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import communication_demo_data  # noqa: E402


def main() -> int:
    import sqlite3

    db = os.environ.get("DB_PATH", str(ROOT / "data.db"))
    conn = sqlite3.connect(db)
    stats = communication_demo_data.seed_all(conn, force=True)
    conn.commit()
    conn.close()
    print(stats)
    print(f"Demo matrix: {len(communication_demo_data.demo_matrix_summary())} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
