"""Gmail API Pub/Sub push — optional true event-driven sync (bandwagon).

Requires OAuth (not app-password):
  GMAIL_PUSH_ENABLED=1
  GMAIL_OAUTH_CLIENT_ID / GMAIL_OAUTH_CLIENT_SECRET / GMAIL_OAUTH_REFRESH_TOKEN
  GMAIL_PUBSUB_TOPIC=projects/.../topics/...
  GMAIL_PUSH_STATE_PATH=/opt/onboarding-email-relay/.gmail_push_state.json

Uses history.list incremental fetch — no inbox scan.
"""
from __future__ import annotations

import base64
import json
import logging
import os
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("onboarding.gmail_push")

STATE_PATH = Path(
    os.environ.get("GMAIL_PUSH_STATE_PATH", "/opt/onboarding-email-relay/.gmail_push_state.json")
)


def is_configured() -> bool:
    if os.environ.get("GMAIL_PUSH_ENABLED", "").strip().lower() not in ("1", "true", "yes"):
        return False
    return bool(
        os.environ.get("GMAIL_OAUTH_CLIENT_ID", "").strip()
        and os.environ.get("GMAIL_OAUTH_CLIENT_SECRET", "").strip()
        and os.environ.get("GMAIL_OAUTH_REFRESH_TOKEN", "").strip()
        and os.environ.get("GMAIL_PUBSUB_TOPIC", "").strip()
    )


def _load_state() -> dict[str, Any]:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save_state(data: dict[str, Any]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_PATH)


def _gmail_service():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = Credentials(
        token=None,
        refresh_token=os.environ["GMAIL_OAUTH_REFRESH_TOKEN"].strip(),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["GMAIL_OAUTH_CLIENT_ID"].strip(),
        client_secret=os.environ["GMAIL_OAUTH_CLIENT_SECRET"].strip(),
        scopes=["https://www.googleapis.com/auth/gmail.readonly"],
    )
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def register_watch() -> dict[str, Any]:
    """Call users.watch — renew every ~7 days."""
    topic = os.environ["GMAIL_PUBSUB_TOPIC"].strip()
    svc = _gmail_service()
    body = {"topicName": topic, "labelIds": ["INBOX"]}
    resp = svc.users().watch(userId="me", body=body).execute()
    state = _load_state()
    state["history_id"] = resp.get("historyId")
    state["expiration"] = resp.get("expiration")
    _save_state(state)
    logger.info("gmail watch registered: historyId=%s", state.get("history_id"))
    return resp


def sync_history_delta(start_history_id: str) -> list[dict]:
    """Incremental fetch via history.list → communication records."""
    import email_client

    mb_list = email_client.list_gmail_mailbox_configs()
    if not mb_list:
        return []
    mb = mb_list[0]
    svc = _gmail_service()
    records: list[dict] = []
    page_token = None
    while True:
        req = svc.users().history().list(
            userId="me",
            startHistoryId=start_history_id,
            historyTypes=["messageAdded"],
            labelId="INBOX",
        )
        if page_token:
            req = req.pageToken(page_token)
        hist = req.execute()
        for block in hist.get("history") or []:
            for added in block.get("messagesAdded") or []:
                msg_meta = added.get("message") or {}
                msg_id = msg_meta.get("id")
                if not msg_id:
                    continue
                try:
                    full = (
                        svc.users()
                        .messages()
                        .get(userId="me", id=msg_id, format="full")
                        .execute()
                    )
                    rec = _gmail_api_message_to_record(full, mb)
                    if rec:
                        records.append(rec)
                except Exception as e:
                    logger.warning("gmail message get %s: %s", msg_id, e)
        page_token = hist.get("nextPageToken")
        if not page_token:
            new_hid = hist.get("historyId")
            if new_hid:
                state = _load_state()
                state["history_id"] = new_hid
                _save_state(state)
            break
    return records


def _gmail_api_message_to_record(msg: dict, mb) -> Optional[dict]:
    import email_classifier
    from email.utils import parsedate_to_datetime, parseaddr

    headers = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}
    message_id = (headers.get("message-id") or "").strip()
    if not message_id:
        return None
    subject = headers.get("subject") or "(无主题)"
    from_raw = headers.get("from") or ""
    sender_name, sender_email = parseaddr(from_raw)
    body = _extract_gmail_body(msg.get("payload", {}))
    enrich = email_classifier.enrich_email(
        subject=subject,
        body=body,
        sender_name=sender_name or "",
        sender_email=sender_email or "",
        use_hermes=False,
        entity_id=message_id,
    )
    import email_client
    from datetime import datetime

    received_at = datetime.now().isoformat()
    if headers.get("date"):
        try:
            received_at = parsedate_to_datetime(headers["date"]).isoformat()
        except Exception:
            pass
    now = datetime.now().isoformat()
    return {
        "channel": "email",
        "conv_type": "group",
        "purpose": enrich["purpose"],
        "read_status": "unread",
        "reply_status": "unreplied",
        "title": subject[:120],
        "body": body[:2000],
        "sender_name": sender_name or sender_email,
        "sender_id": sender_email,
        "sender_email": sender_email,
        "chat_id": sender_email,
        "chat_name": subject[:80],
        "external_message_id": message_id,
        "is_high_priority": 0,
        "chat_mode": "email",
        "received_at": received_at,
        "classified_at": now,
        "raw_json": json.dumps({"subject": subject, "from": from_raw, "gmail_id": msg.get("id")}, ensure_ascii=False)[:4000],
        "board_visible": 1,
        "hidden_reason": "",
        "msg_type": "email",
        "mentions_me": 0,
        "mentions_all": 0,
        "quotes_me": 0,
        "to_me": 1,
        "in_spam": 0,
        "ai_summary": enrich.get("summary") or "",
        "mailbox_provider": mb.provider,
        "mailbox_address": mb.address,
        "open_url": email_client.build_email_open_url(
            provider=mb.provider, message_id=message_id, subject=subject, sender_email=sender_email
        ),
    }


def _extract_gmail_body(payload: dict) -> str:
    import base64 as b64

    if payload.get("body", {}).get("data"):
        raw = b64.urlsafe_b64decode(payload["body"]["data"] + "==")
        return raw.decode("utf-8", errors="replace")[:4000]
    for part in payload.get("parts") or []:
        if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
            raw = b64.urlsafe_b64decode(part["body"]["data"] + "==")
            return raw.decode("utf-8", errors="replace")[:4000]
    return ""


def handle_pubsub_envelope(envelope: dict) -> dict:
    """Process Pub/Sub push JSON body (from subscription)."""
    msg = envelope.get("message") or {}
    data_b64 = msg.get("data") or ""
    if not data_b64:
        return {"skipped": True}
    payload = json.loads(base64.b64decode(data_b64).decode("utf-8"))
    email_addr = payload.get("emailAddress", "")
    history_id = str(payload.get("historyId") or "")
    state = _load_state()
    start = str(state.get("history_id") or history_id)
    records = sync_history_delta(start)
    return {"email": email_addr, "history_id": history_id, "records": len(records), "pushed": records}
