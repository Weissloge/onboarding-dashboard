#!/usr/bin/env python3
"""Remove all demo/test communication rows before production go-live.

Usage:
  DB_PATH=./data.db python3 scripts/purge_demo_communications.py --yes
  DB_PATH=./data.db python3 scripts/purge_demo_communications.py --yes --sync-feishu --sync-email

After purge, set ONBOARDING_DEMO_DATA=0 in .env and restart onboarding-api so demo
rows are not re-inserted on the next startup.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import communication_demo_data  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Purge demo communication test data")
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Skip confirmation prompt",
    )
    parser.add_argument(
        "--sync-feishu",
        action="store_true",
        help="Run Feishu IM sync after purge (requires OAuth)",
    )
    parser.add_argument(
        "--sync-email",
        action="store_true",
        help="Run email IMAP sync after purge (or demo if unconfigured)",
    )
    parser.add_argument(
        "--db",
        default=os.environ.get("DB_PATH", str(ROOT / "data.db")),
        help="SQLite path (default: DB_PATH env or ./data.db)",
    )
    args = parser.parse_args()

    if not args.yes:
        print("This will DELETE all demo communication rows (id prefix demo*).")
        print("Real Feishu/email rows (non-demo external_message_id) are kept.")
        try:
            confirm = input("Type yes to continue: ").strip().lower()
        except EOFError:
            confirm = ""
        if confirm not in ("yes", "y"):
            print("Aborted.")
            return 1

    import sqlite3

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    before = conn.execute(
        "SELECT COUNT(*) FROM communications WHERE id LIKE 'demo%'"
    ).fetchone()[0]
    stats = communication_demo_data.purge_all(conn)
    conn.commit()
    after = conn.execute(
        "SELECT COUNT(*) FROM communications WHERE id LIKE 'demo%'"
    ).fetchone()[0]
    conn.close()

    print(f"Demo rows before: {before}, deleted: {stats['deleted']}, remaining demo: {after}")
    print()
    print("Next steps for production go-live:")
    print("  1. Add ONBOARDING_DEMO_DATA=0 to server .env")
    print("  2. systemctl restart onboarding-api")
    if args.sync_feishu or args.sync_email:
        print("  3. Re-sync real data (running now if configured)…")
    else:
        print("  3. Re-sync: python3 scripts/feishu_im_sync.py")
        print("             curl -X POST …/api/sync/email  (or --sync-email here)")

    if args.sync_feishu:
        try:
            import feishu_client
            import feishu_im_client

            if not feishu_client.feishu_configured():
                print("Feishu OAuth not configured — skip IM sync", file=sys.stderr)
            else:
                conn = sqlite3.connect(args.db)
                token = feishu_client.get_user_access_token()
                im_stats = feishu_im_client.sync_feishu_im_to_board(conn, token)
                conn.commit()
                conn.close()
                print("Feishu IM sync:", im_stats)
        except Exception as e:
            print(f"Feishu IM sync failed: {e}", file=sys.stderr)
            return 2

    if args.sync_email:
        try:
            import sqlite3
            import email_client

            conn = sqlite3.connect(args.db)
            email_stats = email_client.sync_email_to_board(conn)
            conn.commit()
            conn.close()
            print("Email sync:", email_stats)
        except Exception as e:
            print(f"Email sync failed: {e}", file=sys.stderr)
            return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
