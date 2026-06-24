#!/usr/bin/env python3
"""Gmail relay IDLE on US VPS — event fetch → domestic API."""
from __future__ import annotations

import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import email_watch_runner

logger = logging.getLogger("onboarding.email_relay_idle")


def _relay_sequences(mb, nums: list[bytes]) -> None:
    import email_relay_agent as relay

    known = relay.fetch_known_ids(mailbox=mb.address, provider=mb.provider)
    import email_client

    records, scan = email_client.scan_mailbox_sequences(mb, nums, known)
    ingest = relay.push_records(records) if records else {"created": 0}
    logger.info("%s relay event: scan=%s ingest=%s", mb.address, scan, ingest)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    import email_client

    mailboxes = email_client.list_gmail_mailbox_configs()
    if not mailboxes:
        logger.info("no Gmail mailboxes for relay idle")
        return 0
    if len(mailboxes) == 1:
        mb = mailboxes[0]
        email_watch_runner.run_mailbox_idle_loop(
            mb,
            app="工作看板·Gmail中继",
            on_sequences=lambda nums: _relay_sequences(mb, nums),
        )
        return 0
    with ThreadPoolExecutor(max_workers=len(mailboxes)) as pool:
        for mb in mailboxes:
            pool.submit(
                email_watch_runner.run_mailbox_idle_loop,
                mb,
                app="工作看板·Gmail中继",
                on_sequences=lambda nums, m=mb: _relay_sequences(m, nums),
            )
        import time

        while True:
            time.sleep(3600)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
