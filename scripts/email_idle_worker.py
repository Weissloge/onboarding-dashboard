#!/usr/bin/env python3
"""IMAP IDLE — QQ/domestic mailboxes; event-driven single-message fetch."""
from __future__ import annotations

import logging
import os
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import email_watch_runner

logger = logging.getLogger("onboarding.email_idle")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

DB_PATH = os.environ.get("DB_PATH", str(ROOT / "data.db"))


def _sync_sequences(mb, nums: list[bytes]) -> None:
    import email_client

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    email_client._configure_sqlite_conn(conn)
    try:
        import feishu_im_client

        feishu_im_client.ensure_communications_table(conn)
        stats = email_client.sync_mailbox_sequences_to_board(conn, mb, nums)
        logger.info("%s event sync: %s", mb.address, stats)
    finally:
        conn.close()


def _daily_reconcile(mb) -> None:
    """Light per-mailbox reconcile on IDLE keepalive (not full multi-mailbox scan)."""
    import email_client

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    email_client._configure_sqlite_conn(conn)
    try:
        one = email_client._sync_one_mailbox(conn, mb, days=2)
        conn.commit()
        logger.info("%s idle keepalive reconcile: %s", mb.address, one)
    finally:
        conn.close()


def main() -> int:
    import email_client

    if not email_client.email_configured():
        logger.info("email not configured, exit")
        return 0
    mailboxes = email_client.list_mailbox_configs()
    if not mailboxes:
        return 0
    if len(mailboxes) == 1:
        mb = mailboxes[0]
        email_watch_runner.run_mailbox_idle_loop(
            mb,
            app="工作看板",
            on_sequences=lambda nums: _sync_sequences(mb, nums),
            on_reconcile=lambda: _daily_reconcile(mb),
        )
        return 0
    with ThreadPoolExecutor(max_workers=len(mailboxes)) as pool:
        for mb in mailboxes:
            pool.submit(
                email_watch_runner.run_mailbox_idle_loop,
                mb,
                app="工作看板",
                on_sequences=lambda nums, m=mb: _sync_sequences(m, nums),
                on_reconcile=lambda m=mb: _daily_reconcile(m),
            )
        while True:
            import time

            time.sleep(3600)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
