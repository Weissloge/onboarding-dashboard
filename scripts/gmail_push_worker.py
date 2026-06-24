#!/usr/bin/env python3
"""Gmail Pub/Sub pull worker (bandwagon) — true push, no IMAP scan."""
from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

logger = logging.getLogger("onboarding.gmail_push_worker")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def main() -> int:
    import alert_service
    import email_relay_agent as relay
    import gmail_push

    if not gmail_push.is_configured():
        logger.info("Gmail Pub/Sub not configured — use email_relay_idle_worker (IMAP IDLE)")
        return 0

    try:
        from google.cloud import pubsub_v1
    except ImportError:
        logger.error("pip install -r requirements-email-push.txt")
        return 1

    project = __import__("os").environ.get("GMAIL_PUBSUB_PROJECT", "").strip()
    subscription = __import__("os").environ.get("GMAIL_PUBSUB_SUBSCRIPTION", "").strip()
    if not project or not subscription:
        logger.error("GMAIL_PUBSUB_PROJECT and GMAIL_PUBSUB_SUBSCRIPTION required")
        return 1

    gmail_push.register_watch()
    subscriber = pubsub_v1.SubscriberClient()
    sub_path = subscriber.subscription_path(project, subscription)
    retry = alert_service.RetryState(app="工作看板·Gmail Push", component="Pub/Sub")

    def callback(message):
        try:
            payload = json.loads(message.data.decode("utf-8"))
            history_id = str(payload.get("historyId") or "")
            state = gmail_push._load_state()
            start = str(state.get("history_id") or history_id)
            records = gmail_push.sync_history_delta(start)
            if records:
                ingest = relay.push_records(records)
                logger.info("pubsub: %d records ingest=%s", len(records), ingest)
            message.ack()
            retry.record_success()
        except Exception as e:
            logger.warning("pubsub callback error: %s", e)
            time.sleep(retry.record_failure(e))
            message.nack()

    logger.info("listening %s", sub_path)
    streaming = subscriber.subscribe(sub_path, callback=callback)
    try:
        streaming.result()
    except KeyboardInterrupt:
        streaming.cancel()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
