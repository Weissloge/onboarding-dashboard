#!/usr/bin/env python3
"""US VPS Gmail relay — pull IMAP here, push records to domestic onboarding API."""
from __future__ import annotations

import json
import logging
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

logger = logging.getLogger("onboarding.email_relay_agent")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def _relay_base() -> str:
    return os.environ.get("EMAIL_RELAY_URL", "https://your-domain.example.com").rstrip("/")


def _relay_token() -> str:
    token = os.environ.get("EMAIL_RELAY_TOKEN", "").strip()
    if not token:
        raise RuntimeError("EMAIL_RELAY_TOKEN not set")
    return token


def _api_json(method: str, path: str, payload: dict | None = None) -> dict:
    url = _relay_base() + path
    data = None
    headers = {
        "X-Email-Relay-Token": _relay_token(),
        "Accept": "application/json",
    }
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {path} HTTP {e.code}: {body[:400]}") from e


def fetch_known_ids(*, mailbox: str, provider: str = "gmail") -> set[str]:
    q = urllib.parse.urlencode({"mailbox": mailbox, "provider": provider})
    data = _api_json("GET", f"/api/internal/email-relay/known-ids?{q}")
    return {str(x).strip() for x in (data.get("ids") or []) if str(x).strip()}


def push_records(records: list[dict]) -> dict:
    if not records:
        return {"received": 0, "created": 0, "skipped": 0}
    return _api_json("POST", "/api/internal/email-relay", {"records": records})


def run_once(*, days: int = 2) -> dict:
    import email_client

    mailboxes = email_client.list_gmail_mailbox_configs()
    if not mailboxes:
        logger.info("no Gmail mailboxes configured on relay agent")
        return {"configured": False, "mailboxes": []}

    summary: dict = {
        "configured": True,
        "mailboxes": [mb.address for mb in mailboxes],
        "accounts": [],
        "created": 0,
        "skipped": 0,
        "errors": 0,
    }
    for mb in mailboxes:
        try:
            known = fetch_known_ids(mailbox=mb.address, provider=mb.provider)
            records, scan = email_client.scan_mailbox_new_records(
                mb, known, days=days
            )
            ingest = push_records(records) if records else {"created": 0, "skipped": 0}
            one = {
                "mailbox": mb.address,
                "scan": scan,
                "ingest": ingest,
            }
            summary["accounts"].append(one)
            summary["created"] += int(ingest.get("created") or 0)
            summary["skipped"] += int(scan.get("skipped") or 0) + int(
                ingest.get("skipped") or 0
            )
            summary["errors"] += int(scan.get("errors") or 0) + int(
                ingest.get("errors") or 0
            )
            logger.info("%s relay: scan=%s ingest=%s", mb.address, scan, ingest)
        except Exception as e:
            logger.warning("relay failed for %s: %s", mb.address, e)
            summary["accounts"].append({"mailbox": mb.address, "error": str(e)})
            summary["errors"] += 1
    return summary


def main() -> int:
    try:
        stats = run_once()
        print(stats)
        return 0
    except Exception as e:
        logger.error("email relay agent failed: %s", e)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
