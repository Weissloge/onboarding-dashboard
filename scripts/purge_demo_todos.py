#!/usr/bin/env python3
"""Remove onboarding seed todos and Feishu/sync smoke-test rows.

Usage:
  DB_PATH=./data.db python3 scripts/purge_demo_todos.py --yes
  DB_PATH=./data.db python3 scripts/purge_demo_todos.py --dry-run
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import todo_demo_data  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Purge demo / test todo rows")
    parser.add_argument("--yes", action="store_true", help="Delete without prompt")
    parser.add_argument("--dry-run", action="store_true", help="List rows only")
    args = parser.parse_args()

    db_path = os.environ.get("DB_PATH", os.path.join(ROOT, "data.db"))
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    demo_rows = todo_demo_data.list_demo_todos(conn)
    print(f"Database: {db_path}")
    print(f"Demo/test todos matched: {len(demo_rows)}")
    for row in demo_rows:
        print(f"  - [{row['id']}] {row['title']} ({row['source']}, {row['stage']})")

    if args.dry_run:
        return 0
    if not demo_rows:
        print("Nothing to delete.")
        return 0
    if not args.yes:
        print("\nRe-run with --yes to delete these rows.")
        return 1

    stats = todo_demo_data.purge_demo_todos(conn)
    remaining = conn.execute("SELECT COUNT(*) FROM todos").fetchone()[0]
    print(f"\nDeleted: {stats['deleted']}")
    print(f"Remaining todos: {remaining}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
