#!/usr/bin/env python3
"""Pull Feishu cloud docs + wikis into knowledge base."""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import feishu_client  # noqa: E402
import feishu_doc_client  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Feishu docs → knowledge base sync")
    parser.add_argument(
        "--reconcile",
        action="store_true",
        help="Full scan (drive + wiki + search); default incremental",
    )
    args = parser.parse_args()

    if not feishu_client.feishu_configured():
        print("Feishu OAuth not configured", file=sys.stderr)
        return 1
    db_path = os.environ.get("DB_PATH", str(ROOT / "data.db"))
    import sqlite3

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    token = feishu_client.get_user_access_token()
    stats = feishu_doc_client.sync_feishu_docs_to_kb(
        conn, token, reconcile=args.reconcile
    )
    conn.close()
    print(stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
