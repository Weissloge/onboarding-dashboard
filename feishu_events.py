"""Feishu event subscription (Webhook) — proactive IM + calendar handling."""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import sqlite3
import threading
from typing import Optional

import feishu_client

logger = logging.getLogger("onboarding.feishu_events")

VERIFICATION_TOKEN = os.environ.get("FEISHU_VERIFICATION_TOKEN", "").strip()
ENCRYPT_KEY = os.environ.get("FEISHU_ENCRYPT_KEY", "").strip()
DB_PATH = os.environ.get("DB_PATH", "/opt/onboarding-dashboard/data.db")

_DOC_EVENT_TYPES = frozenset(
    {
        "drive.file.edit_v1",
        "drive.file.created_in_folder_v1",
        "drive.file.trashed_v1",
        "drive.file.deleted_v1",
    }
)
_DOC_DEBOUNCE_SEC = float(os.environ.get("FEISHU_DOC_EVENT_DEBOUNCE_SEC", "3"))
_doc_pending: dict[str, tuple[str, str]] = {}
_doc_timer: Optional[threading.Timer] = None
_doc_timer_lock = threading.Lock()


def _decrypt_payload(encrypt: str) -> dict:
    if not ENCRYPT_KEY:
        raise RuntimeError("FEISHU_ENCRYPT_KEY not configured")
    try:
        from cryptography.hazmat.backends import default_backend
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except ImportError as e:
        raise RuntimeError(
            "encrypted Feishu events require: pip install cryptography"
        ) from e

    key = hashlib.sha256(ENCRYPT_KEY.encode()).digest()
    raw = base64.b64decode(encrypt)
    iv = raw[:16]
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv), backend=default_backend())
    decryptor = cipher.decryptor()
    plain = decryptor.update(raw[16:]) + decryptor.finalize()
    pad = plain[-1]
    plain = plain[:-pad]
    return json.loads(plain.decode("utf-8"))


def parse_request_body(raw: dict) -> dict:
    """Normalize Feishu webhook body (plain or encrypted)."""
    if raw.get("encrypt"):
        return _decrypt_payload(raw["encrypt"])
    return raw


def verify_token(token: str) -> bool:
    if not VERIFICATION_TOKEN:
        return True
    return token == VERIFICATION_TOKEN


def handle_webhook_payload(body: dict) -> dict:
    """Return HTTP JSON response body for Feishu event callback."""
    if body.get("type") == "url_verification":
        if not verify_token(body.get("token", "")):
            return {"error": "invalid verification token"}
        return {"challenge": body.get("challenge", "")}

    header = body.get("header") or {}
    if VERIFICATION_TOKEN and header.get("token") != VERIFICATION_TOKEN:
        logger.warning("feishu event rejected: token mismatch")
        return {"ok": False}

    event_type = header.get("event_type") or body.get("type") or ""
    event = body.get("event") or {}

    if event_type == "im.message.receive_v1":
        _schedule_im_message_event(event)
        return {"ok": True}

    if event_type == "calendar.calendar.event.changed_v4":
        _schedule_calendar_event(event)
        return {"ok": True}

    if event_type == "calendar.calendar.changed_v4":
        _schedule_calendar_list_changed()
        return {"ok": True}

    if event_type in _DOC_EVENT_TYPES:
        _schedule_doc_event(event_type, event)
        return {"ok": True}

    return {"ok": True, "ignored": event_type or "unknown"}


def _schedule_doc_event(event_type: str, event: dict) -> None:
    """Debounce doc edits — batch sync within a few seconds."""
    file_token = (event.get("file_token") or "").strip()
    file_type = (event.get("file_type") or "docx").strip()
    if event_type in ("drive.file.trashed_v1", "drive.file.deleted_v1"):
        threading.Thread(
            target=_process_doc_removed,
            args=(file_token,),
            daemon=True,
            name="feishu-doc-removed",
        ).start()
        return
    if not file_token:
        return
    global _doc_timer
    with _doc_timer_lock:
        _doc_pending[file_token] = (file_token, file_type)
        if _doc_timer is not None:
            _doc_timer.cancel()
        _doc_timer = threading.Timer(_DOC_DEBOUNCE_SEC, _flush_doc_events)
        _doc_timer.daemon = True
        _doc_timer.start()


def _flush_doc_events() -> None:
    with _doc_timer_lock:
        pending = list(_doc_pending.values())
        _doc_pending.clear()
    if not pending:
        return
    threading.Thread(
        target=_process_doc_events,
        args=(pending,),
        daemon=True,
        name="feishu-doc-sync",
    ).start()


def _process_doc_events(pending: list[tuple[str, str]]) -> None:
    try:
        if not feishu_client.feishu_configured():
            logger.warning("feishu doc event skipped: OAuth not configured")
            return
        import feishu_doc_client

        token = feishu_client.get_user_access_token()
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        results = []
        for file_token, file_type in pending:
            try:
                r = feishu_doc_client.sync_feishu_file_event(
                    conn, token, file_token, file_type
                )
                results.append(r)
            except Exception as e:
                logger.warning("doc event sync failed %s: %s", file_token, e)
        conn.close()
        logger.info("feishu doc events synced: %d files %s", len(results), results[:5])
    except Exception:
        logger.exception("feishu doc event processing failed")


def _process_doc_removed(file_token: str) -> None:
    if not file_token:
        return
    try:
        import knowledge_client

        conn = sqlite3.connect(DB_PATH)
        knowledge_client.ensure_kb_tables(conn)
        for kind in ("event", "drive", "search", "wiki"):
            ext = f"feishu:{kind}:{file_token}"
            conn.execute("DELETE FROM kb_items WHERE external_id=? OR origin_id=?", (ext, file_token))
        conn.execute(
            "DELETE FROM kb_items WHERE external_id LIKE ? OR origin_id=?",
            (f"feishu:%:{file_token}", file_token),
        )
        conn.commit()
        conn.close()
        logger.info("feishu doc removed from kb: %s", file_token[:16])
    except Exception:
        logger.exception("feishu doc remove failed")


def _schedule_im_message_event(event: dict) -> None:
    threading.Thread(
        target=_process_im_message_event,
        args=(event,),
        daemon=True,
        name="feishu-im-event",
    ).start()


def _schedule_calendar_event(event: dict) -> None:
    """Debounce calendar pushes (Feishu aggregates within ~3s)."""
    global _calendar_timer
    with _calendar_timer_lock:
        if _calendar_timer is not None:
            _calendar_timer.cancel()
        _calendar_timer = threading.Timer(
            _CALENDAR_DEBOUNCE_SEC,
            _process_calendar_event,
            args=(dict(event),),
        )
        _calendar_timer.daemon = True
        _calendar_timer.start()


def _schedule_calendar_list_changed() -> None:
    threading.Thread(
        target=_process_calendar_list_changed,
        daemon=True,
        name="feishu-calendar-list",
    ).start()


def _process_im_message_event(event: dict) -> None:
    try:
        if not feishu_client.feishu_configured():
            logger.warning("feishu event skipped: OAuth not configured")
            return
        import feishu_im_client

        token = feishu_client.get_user_access_token()
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        stats = feishu_im_client.ingest_im_event(conn, token, event)
        conn.commit()
        conn.close()
        logger.info("feishu im event ingested: %s", stats)
    except Exception:
        logger.exception("feishu im event processing failed")


def _process_calendar_event(event: dict) -> None:
    try:
        if not feishu_client.feishu_configured():
            logger.warning("calendar event skipped: OAuth not configured")
            return

        calendar_id = (event.get("calendar_id") or "").strip()
        change_type = (event.get("change_type") or "").strip().lower()
        event_id = (event.get("event_id") or event.get("eventId") or "").strip()

        token = feishu_client.get_user_access_token()
        if calendar_id and not feishu_client.is_personal_calendar(calendar_id, token):
            logger.info(
                "calendar event ignored: not personal calendar (%s…)",
                calendar_id[:24],
            )
            return

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")

        removed: dict = {}
        if change_type == "delete" and event_id:
            removed = feishu_client.handle_calendar_event_removed(conn, event_id)
            conn.commit()

        stats = feishu_client.sync_feishu_calendar_to_board(conn, token)
        pushed = feishu_client.push_manual_todos_to_feishu_calendar(conn, token)
        conn.close()

        import sync_state

        c2 = sqlite3.connect(DB_PATH)
        sync_state.touch_sync_state(c2, "feishu_calendar_last_push")
        c2.commit()
        c2.close()

        logger.info(
            "feishu calendar event synced: change=%s removed=%s pull=%s pushed=%s",
            change_type or "unknown",
            removed,
            stats,
            pushed,
        )
    except Exception:
        logger.exception("feishu calendar event processing failed")


def _process_calendar_list_changed() -> None:
    try:
        if not feishu_client.feishu_configured():
            return
        token = feishu_client.get_user_access_token()
        sub = feishu_client.ensure_calendar_event_subscription(token)
        logger.info("feishu calendar list changed; subscription refresh: %s", sub)
    except Exception:
        logger.exception("feishu calendar list changed handler failed")


def try_decrypt_import() -> bool:
    if not ENCRYPT_KEY:
        return True
    try:
        import cryptography  # noqa: F401

        return True
    except ImportError:
        logger.error("FEISHU_ENCRYPT_KEY set but cryptography package missing")
        return False


def encryption_required() -> bool:
    return bool(ENCRYPT_KEY or VERIFICATION_TOKEN)
