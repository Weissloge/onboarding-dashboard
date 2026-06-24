"""Gmail relay: US VPS pulls IMAP, domestic board ingests via token API."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import sqlite3
import uuid
from datetime import datetime
from typing import Any

logger = logging.getLogger("onboarding.email_relay")


def relay_token_configured() -> bool:
    return bool(os.environ.get("EMAIL_RELAY_TOKEN", "").strip())


def verify_relay_token(header_value: str | None) -> bool:
    expected = os.environ.get("EMAIL_RELAY_TOKEN", "").strip()
    if not expected:
        return False
    supplied = (header_value or "").strip()
    if not supplied:
        return False
    return hmac.compare_digest(supplied, expected)


def gmail_relay_enabled() -> bool:
    return os.environ.get("EMAIL_GMAIL_RELAY_ENABLED", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def known_message_ids(
    conn: sqlite3.Connection,
    *,
    mailbox_address: str = "",
    provider: str = "",
) -> list[str]:
    import email_client

    email_client.migrate_email_columns(conn)
    clauses = ["channel='email'", "external_message_id IS NOT NULL", "external_message_id != ''"]
    params: list[str] = []
    addr = (mailbox_address or "").strip().lower()
    prov = (provider or "").strip().lower()
    if addr:
        clauses.append("LOWER(mailbox_address)=?")
        params.append(addr)
    if prov:
        clauses.append("LOWER(COALESCE(mailbox_provider, ''))=?")
        params.append(prov)
    sql = (
        "SELECT external_message_id FROM communications WHERE "
        + " AND ".join(clauses)
    )
    rows = conn.execute(sql, params).fetchall()
    return [str(r[0]).strip() for r in rows if r and r[0]]


def ingest_records(conn: sqlite3.Connection, records: list[dict[str, Any]]) -> dict[str, Any]:
    import email_client
    import feishu_im_client

    feishu_im_client.ensure_communications_table(conn)
    email_client.migrate_email_columns(conn)

    stats = {"received": len(records), "created": 0, "skipped": 0, "errors": 0}
    if not records:
        return stats

    for raw in records:
        try:
            message_id = str(raw.get("external_message_id") or "").strip()
            if not message_id:
                stats["skipped"] += 1
                continue
            exists = conn.execute(
                "SELECT 1 FROM communications WHERE channel='email' AND external_message_id=? LIMIT 1",
                (message_id,),
            ).fetchone()
            if exists:
                stats["skipped"] += 1
                continue

            cid = str(raw.get("id") or "").strip() or ("e" + uuid.uuid4().hex[:10])
            now = datetime.now().isoformat()
            row = {
                "id": cid,
                "channel": "email",
                "conv_type": raw.get("conv_type") or "group",
                "purpose": raw.get("purpose") or "unclassified",
                "read_status": raw.get("read_status") or "unread",
                "reply_status": raw.get("reply_status") or "unreplied",
                "title": str(raw.get("title") or "")[:120],
                "body": str(raw.get("body") or "")[:2000],
                "sender_name": raw.get("sender_name") or "",
                "sender_id": raw.get("sender_id") or raw.get("sender_email") or "",
                "sender_email": raw.get("sender_email") or "",
                "chat_id": raw.get("chat_id") or raw.get("sender_email") or "",
                "chat_name": str(raw.get("chat_name") or "")[:80],
                "external_message_id": message_id,
                "is_high_priority": int(raw.get("is_high_priority") or 0),
                "chat_mode": raw.get("chat_mode") or "email",
                "received_at": raw.get("received_at") or now,
                "classified_at": raw.get("classified_at") or now,
                "raw_json": str(raw.get("raw_json") or "")[:4000],
                "updated_at": now,
                "board_visible": int(raw.get("board_visible", 1)),
                "hidden_reason": raw.get("hidden_reason") or "",
                "msg_type": raw.get("msg_type") or "email",
                "mentions_me": int(raw.get("mentions_me") or 0),
                "mentions_all": int(raw.get("mentions_all") or 0),
                "quotes_me": int(raw.get("quotes_me") or 0),
                "to_me": int(raw.get("to_me", 1)),
                "in_spam": int(raw.get("in_spam") or 0),
                "ai_summary": str(raw.get("ai_summary") or "")[:500],
                "mailbox_provider": raw.get("mailbox_provider") or "gmail",
                "mailbox_address": raw.get("mailbox_address") or "",
                "open_url": raw.get("open_url") or "",
            }
            conn.execute(
                """
                INSERT INTO communications(
                    id, channel, conv_type, purpose, read_status, reply_status,
                    title, body, sender_name, sender_id, sender_email, chat_id, chat_name,
                    external_message_id, is_high_priority, chat_mode, received_at,
                    classified_at, raw_json, updated_at,
                    board_visible, hidden_reason, msg_type,
                    mentions_me, mentions_all, quotes_me,
                    to_me, in_spam,
                    ai_summary, mailbox_provider, mailbox_address, open_url
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                tuple(row[k] for k in (
                    "id", "channel", "conv_type", "purpose", "read_status", "reply_status",
                    "title", "body", "sender_name", "sender_id", "sender_email", "chat_id", "chat_name",
                    "external_message_id", "is_high_priority", "chat_mode", "received_at",
                    "classified_at", "raw_json", "updated_at",
                    "board_visible", "hidden_reason", "msg_type",
                    "mentions_me", "mentions_all", "quotes_me",
                    "to_me", "in_spam",
                    "ai_summary", "mailbox_provider", "mailbox_address", "open_url",
                )),
            )
            stats["created"] += 1
        except Exception as e:
            logger.warning("relay ingest row failed: %s", e)
            stats["errors"] += 1

    backfill = email_client.backfill_email_enrichment(conn, limit=40)
    stats["backfill"] = backfill
    conn.commit()
    return stats
