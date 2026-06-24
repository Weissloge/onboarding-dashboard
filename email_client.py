"""Email (IMAP) sync into communications board — channel=email."""
from __future__ import annotations

import email
import imaplib
import json
import logging
import os
import re
import socket
import sqlite3
import ssl
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.header import decode_header
from email.message import Message
from email.utils import parsedate_to_datetime, parseaddr
from typing import Optional
from urllib.parse import quote

logger = logging.getLogger("onboarding.email")

TZ_CST = timezone(timedelta(hours=8))
IMAP_TIMEOUT_SEC = int(os.environ.get("EMAIL_IMAP_TIMEOUT_SEC", "15"))
SQLITE_BUSY_TIMEOUT_MS = int(os.environ.get("EMAIL_SQLITE_BUSY_TIMEOUT_MS", "30000"))
EMAIL_HEADER_PEEK = "BODY.PEEK[HEADER.FIELDS (FROM TO CC SUBJECT MESSAGE-ID DATE)]"
EMAIL_MSGID_PEEK = "BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)]"
EMAIL_SCAN_LIMIT = int(os.environ.get("EMAIL_IMAP_SCAN_LIMIT", "80"))


def _configure_sqlite_conn(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")


IMAP_HOST = os.environ.get("EMAIL_IMAP_HOST", "").strip()
IMAP_PORT = int(os.environ.get("EMAIL_IMAP_PORT", "993") or "993")
IMAP_USER = os.environ.get("EMAIL_IMAP_USER", "").strip()
IMAP_PASSWORD = os.environ.get("EMAIL_IMAP_PASSWORD", "").strip()
MY_EMAIL = (
    os.environ.get("EMAIL_ADDRESS", "").strip().lower()
    or IMAP_USER.lower()
)
SPAM_FOLDER_HINTS = ("spam", "junk", "垃圾箱", "垃圾邮件", "trash", "deleted")

MAILBOX_PROVIDER_LABELS = {
    "qq": "QQ邮箱",
    "gmail": "Gmail",
    "google": "Google",
    "feishu": "飞书邮箱",
    "outlook": "Outlook",
    "other": "邮箱",
}


@dataclass(frozen=True)
class MailboxConfig:
    key: str
    host: str
    port: int
    user: str
    password: str
    address: str

    @property
    def provider(self) -> str:
        return detect_mailbox_provider(self.host, self.user)

    def my_addresses(self) -> set[str]:
        addrs: set[str] = set()
        for part in re.split(r"[,;\s]+", self.address or ""):
            if part.strip():
                addrs.add(part.strip().lower())
        if self.user:
            addrs.add(self.user.strip().lower())
        for addr in list(addrs):
            m = re.match(r"^(\d+)@qq\.com$", addr)
            if m:
                addrs.add(f"kr{m.group(1)}@foxmail.com")
            m2 = re.match(r"^kr(\d+)@foxmail\.com$", addr)
            if m2:
                addrs.add(f"{m2.group(1)}@qq.com")
        return addrs


def _mailbox_from_env(
    *,
    prefix: str,
    key: str,
    default_host: str = "",
) -> Optional[MailboxConfig]:
    user = os.environ.get(f"{prefix}IMAP_USER", "").strip()
    password = os.environ.get(f"{prefix}IMAP_PASSWORD", "").strip()
    if not user or not password:
        return None
    host = os.environ.get(f"{prefix}IMAP_HOST", default_host).strip() or default_host
    if not host:
        return None
    port = int(os.environ.get(f"{prefix}IMAP_PORT", "993") or "993")
    addr_key = f"{prefix}ADDRESS" if prefix else "EMAIL_ADDRESS"
    address = (
        os.environ.get(addr_key, "").strip().lower()
        or user.lower()
    )
    return MailboxConfig(key=key, host=host, port=port, user=user, password=password, address=address)


def list_mailbox_configs(*, for_local_sync: bool = True) -> list[MailboxConfig]:
    """All configured IMAP mailboxes (legacy EMAIL_* + optional EMAIL_GMAIL_*)."""
    configs: list[MailboxConfig] = []
    seen: set[str] = set()

    legacy = _mailbox_from_env(prefix="EMAIL_", key="primary", default_host=IMAP_HOST)
    if legacy and legacy.host and legacy.user and legacy.password:
        configs.append(legacy)
        seen.add(legacy.address)

    gmail = _mailbox_from_env(
        prefix="EMAIL_GMAIL_",
        key="gmail",
        default_host="imap.gmail.com",
    )
    if gmail and gmail.address not in seen:
        configs.append(gmail)
        seen.add(gmail.address)

    raw = os.environ.get("EMAIL_ACCOUNTS_JSON", "").strip()
    if raw:
        try:
            for i, item in enumerate(json.loads(raw)):
                if not isinstance(item, dict):
                    continue
                addr = (item.get("address") or item.get("user") or "").strip().lower()
                if not addr or addr in seen:
                    continue
                host = (item.get("host") or "").strip()
                user = (item.get("user") or "").strip()
                password = (item.get("password") or "").strip()
                if not host or not user or not password:
                    continue
                mb = MailboxConfig(
                    key=str(item.get("key") or f"mbox{i}"),
                    host=host,
                    port=int(item.get("port") or 993),
                    user=user,
                    password=password,
                    address=addr,
                )
                configs.append(mb)
                seen.add(addr)
        except json.JSONDecodeError as e:
            logger.warning("EMAIL_ACCOUNTS_JSON invalid: %s", e)

    if for_local_sync:
        try:
            from email_relay import gmail_relay_enabled

            if gmail_relay_enabled():
                configs = [mb for mb in configs if mb.provider != "gmail"]
        except ImportError:
            pass
    return configs


def list_gmail_mailbox_configs() -> list[MailboxConfig]:
    """Gmail mailboxes for US relay agent (ignores EMAIL_GMAIL_RELAY_ENABLED)."""
    configs: list[MailboxConfig] = []
    seen: set[str] = set()
    gmail = _mailbox_from_env(
        prefix="EMAIL_GMAIL_",
        key="gmail",
        default_host="imap.gmail.com",
    )
    if gmail:
        configs.append(gmail)
        seen.add(gmail.address)
    raw = os.environ.get("EMAIL_ACCOUNTS_JSON", "").strip()
    if raw:
        try:
            for i, item in enumerate(json.loads(raw)):
                if not isinstance(item, dict):
                    continue
                host = (item.get("host") or "").strip().lower()
                user = (item.get("user") or "").strip().lower()
                if "gmail" not in host and not user.endswith("@gmail.com"):
                    continue
                addr = (item.get("address") or item.get("user") or "").strip().lower()
                if not addr or addr in seen:
                    continue
                password = (item.get("password") or "").strip()
                if not host or not user or not password:
                    continue
                mb = MailboxConfig(
                    key=str(item.get("key") or f"gmail{i}"),
                    host=host,
                    port=int(item.get("port") or 993),
                    user=user,
                    password=password,
                    address=addr,
                )
                configs.append(mb)
                seen.add(addr)
        except json.JSONDecodeError:
            pass
    return configs


def find_mailbox_config(*, mailbox_address: str = "", mailbox_provider: str = "") -> Optional[MailboxConfig]:
    addr = (mailbox_address or "").strip().lower()
    configs = list_mailbox_configs()
    if addr:
        for mb in configs:
            if mb.address == addr or mb.user.lower() == addr:
                return mb
    prov = (mailbox_provider or "").strip().lower()
    if prov:
        for mb in configs:
            if mb.provider == prov:
                return mb
    return configs[0] if configs else None


def email_configured() -> bool:
    return bool(list_mailbox_configs())


def _my_email_addresses() -> set[str]:
    addrs: set[str] = set()
    for mb in list_mailbox_configs():
        addrs.update(mb.my_addresses())
    return addrs


def detect_mailbox_provider(host: str = "", user: str = "") -> str:
    host_l = (host or IMAP_HOST).lower()
    user_l = (user or IMAP_USER or MY_EMAIL).lower()
    if "qq.com" in host_l or user_l.endswith("@qq.com") or user_l.endswith("@foxmail.com"):
        return "qq"
    if "gmail.com" in host_l or "googlemail.com" in host_l or user_l.endswith("@gmail.com"):
        return "gmail"
    if "feishu" in host_l or "larksuite" in host_l:
        return "feishu"
    if "outlook" in host_l or "office365" in host_l or "hotmail" in host_l:
        return "outlook"
    return "other"


def mailbox_address() -> str:
    configs = list_mailbox_configs()
    if configs:
        return configs[0].address
    raw = os.environ.get("EMAIL_ADDRESS", "").strip()
    if raw:
        first = re.split(r"[,;\s]+", raw)[0].strip()
        if first:
            return first.lower()
    return (IMAP_USER or MY_EMAIL or "").lower()


def build_email_open_url(
    *,
    provider: str,
    message_id: str,
    subject: str,
    sender_email: str,
) -> str:
    mid = (message_id or "").strip().strip("<>")
    subj = (subject or "").strip()
    sender = (sender_email or "").strip()
    prov = (provider or "other").lower()
    if prov in ("gmail", "google") and mid:
        q = quote(f"rfc822msgid:{mid}", safe="")
        return f"https://mail.google.com/mail/u/0/#search/{q}"
    if prov == "qq":
        if subj:
            return f"https://wx.mail.qq.com/home/index?subject={quote(subj)}"
        return "https://wx.mail.qq.com/home/index"
    if prov == "feishu":
        return "https://www.feishu.cn/mail/"
    if sender and subj:
        return f"mailto:{quote(sender)}?subject={quote('Re: ' + subj)}"
    if sender:
        return f"mailto:{quote(sender)}"
    return ""


def migrate_purpose_marketing(conn) -> None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='communications'"
    ).fetchone()
    if not row or not row[0] or "'marketing'" in row[0]:
        return
    cols = [r[1] for r in conn.execute("PRAGMA table_info(communications)")]
    if not cols:
        return
    conn.execute("CREATE TABLE IF NOT EXISTS _comm_purpose_mig AS SELECT * FROM communications")
    conn.execute("DROP TABLE communications")
    import feishu_im_client

    feishu_im_client.ensure_communications_table(conn)
    migrate_email_columns(conn)
    try:
        import communication_visibility

        communication_visibility.migrate_visibility_columns(conn)
    except Exception as e:
        logger.warning("visibility migrate during purpose marketing: %s", e)
    try:
        import communication_rounds

        communication_rounds.ensure_conversation_rounds_schema(conn)
    except Exception as e:
        logger.warning("rounds migrate during purpose marketing: %s", e)
    new_cols = {r[1] for r in conn.execute("PRAGMA table_info(communications)")}
    common = [c for c in cols if c in new_cols]
    if common:
        common_sql = ", ".join(common)
        conn.execute(
            f"INSERT INTO communications ({common_sql}) SELECT {common_sql} FROM _comm_purpose_mig"
        )
    conn.execute("DROP TABLE IF EXISTS _comm_purpose_mig")


def migrate_email_columns(conn) -> None:
    migrate_purpose_marketing(conn)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(communications)")}
    additions = [
        ("to_me", "INTEGER NOT NULL DEFAULT 1"),
        ("in_spam", "INTEGER NOT NULL DEFAULT 0"),
        ("sender_email", "TEXT DEFAULT ''"),
        ("ai_summary", "TEXT DEFAULT ''"),
        ("mailbox_provider", "TEXT DEFAULT ''"),
        ("mailbox_address", "TEXT DEFAULT ''"),
        ("open_url", "TEXT DEFAULT ''"),
    ]
    for name, ddl in additions:
        if name not in cols:
            conn.execute(f"ALTER TABLE communications ADD COLUMN {name} {ddl}")


def backfill_email_enrichment(conn, limit: int = 80) -> dict:
    migrate_email_columns(conn)
    rows = conn.execute(
        """
        SELECT id, title, body, sender_name, sender_email, external_message_id,
               mailbox_provider, mailbox_address, open_url, raw_json
        FROM communications
        WHERE channel='email'
          AND (COALESCE(ai_summary, '')='' OR COALESCE(mailbox_provider, '')=''
               OR COALESCE(open_url, '')='')
        ORDER BY received_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    stats = {"updated": 0, "skipped": 0}
    if not rows:
        return stats
    import email_classifier

    for row in rows:
        try:
            subject = row["title"] or ""
            body = row["body"] or ""
            if row["raw_json"]:
                try:
                    raw = json.loads(row["raw_json"])
                    subject = raw.get("subject") or subject
                except json.JSONDecodeError:
                    pass
            enrich = email_classifier.enrich_email(
                subject=subject,
                body=body,
                sender_name=row["sender_name"] or "",
                sender_email=row["sender_email"] or "",
                use_hermes=True,
                entity_id=row["id"],
            )
            mb = find_mailbox_config(
                mailbox_address=row["mailbox_address"] or "",
                mailbox_provider=row["mailbox_provider"] or "",
            )
            prov = row["mailbox_provider"] or (mb.provider if mb else detect_mailbox_provider())
            addr = row["mailbox_address"] or (mb.address if mb else mailbox_address())
            open_url = row["open_url"] or build_email_open_url(
                provider=prov,
                message_id=row["external_message_id"] or "",
                subject=subject,
                sender_email=row["sender_email"] or "",
            )
            conn.execute(
                """
                UPDATE communications SET
                    purpose=?,
                    ai_summary=?,
                    mailbox_provider=?,
                    mailbox_address=?,
                    open_url=?,
                    classified_at=?,
                    updated_at=?
                WHERE id=?
                """,
                (
                    enrich["purpose"],
                    enrich.get("summary") or "",
                    prov,
                    addr,
                    open_url,
                    datetime.now().isoformat(),
                    datetime.now().isoformat(),
                    row["id"],
                ),
            )
            stats["updated"] += 1
        except Exception as e:
            logger.warning("email backfill failed for %s: %s", row["id"], e)
            stats["skipped"] += 1
    conn.commit()
    return stats


def _decode_header_value(raw: Optional[str]) -> str:
    if not raw:
        return ""
    parts = []
    for frag, enc in decode_header(raw):
        if isinstance(frag, bytes):
            parts.append(frag.decode(enc or "utf-8", errors="replace"))
        else:
            parts.append(str(frag))
    return "".join(parts).strip()


def _normalize_addr_list(header_val: str) -> list[str]:
    addrs = []
    for part in re.split(r",(?=(?:[^\"]*\"[^\"]*\")*[^\"]*$)", header_val or ""):
        _, addr = parseaddr(part.strip())
        if addr:
            addrs.append(addr.lower())
    return addrs


def _is_to_me(msg: Message, mine: set[str]) -> bool:
    targets = _normalize_addr_list(msg.get("To", "")) + _normalize_addr_list(msg.get("Cc", ""))
    if not targets:
        return True
    return any(t in mine for t in targets)


def _extract_body_snippet(msg: Message, limit: int = 500) -> str:
    snippet = ""
    if msg.is_multipart():
        for part in msg.walk():
            ctype = (part.get_content_type() or "").lower()
            disp = (part.get("Content-Disposition") or "").lower()
            if "attachment" in disp:
                continue
            if ctype == "text/plain":
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    snippet = payload.decode(charset, errors="replace").strip()
                    break
            if not snippet and ctype == "text/html":
                payload = part.get_payload(decode=True)
                if payload:
                    charset = part.get_content_charset() or "utf-8"
                    html = payload.decode(charset, errors="replace")
                    snippet = re.sub(r"<[^>]+>", " ", html)
                    snippet = re.sub(r"\s+", " ", snippet).strip()
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            snippet = payload.decode(charset, errors="replace").strip()
    return snippet[:limit]


def _message_received_at(msg: Message) -> datetime:
    raw = msg.get("Date")
    try:
        if raw:
            dt = parsedate_to_datetime(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=TZ_CST)
            return dt.astimezone(TZ_CST)
    except (TypeError, ValueError, OverflowError):
        pass
    return datetime.now(tz=TZ_CST)


def _connect_imap(mb: MailboxConfig) -> imaplib.IMAP4_SSL:
    timeout = IMAP_TIMEOUT_SEC
    if mb.provider == "gmail" or "gmail.com" in mb.host.lower():
        timeout = int(os.environ.get("EMAIL_GMAIL_TIMEOUT_SEC", "25"))
    elif mb.provider == "qq":
        timeout = int(os.environ.get("EMAIL_QQ_TIMEOUT_SEC", "25"))
    if mb.port == 993:
        ctx = ssl.create_default_context()
        return imaplib.IMAP4_SSL(mb.host, mb.port, timeout=timeout, ssl_context=ctx)
    imap = imaplib.IMAP4(mb.host, mb.port)
    imap.sock.settimeout(timeout)
    return imap


def _headers_is_to_me(header_msg: Message, mine: set[str]) -> bool:
    targets = _normalize_addr_list(header_msg.get("To", "")) + _normalize_addr_list(
        header_msg.get("Cc", "")
    )
    if not targets:
        return True
    return any(t in mine for t in targets)


def _parse_header_peek(msg_data) -> tuple[Optional[Message], str]:
    raw, flags = _extract_fetch_payload(msg_data)
    if not raw:
        return None, flags
    try:
        return email.message_from_bytes(raw), flags
    except Exception:
        return None, flags


def _header_received_at(header_msg: Message) -> datetime:
    raw = header_msg.get("Date")
    try:
        if raw:
            dt = parsedate_to_datetime(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=TZ_CST)
            return dt.astimezone(TZ_CST)
    except (TypeError, ValueError, OverflowError):
        pass
    return datetime.now(tz=TZ_CST)


def _known_email_message_ids(conn) -> set[str]:
    return {
        (r[0] or "").strip()
        for r in conn.execute(
            "SELECT external_message_id FROM communications WHERE channel='email'"
        )
        if r[0]
    }


def _peek_message_id(imap: imaplib.IMAP4, num: bytes) -> str:
    status, msg_data = imap.fetch(num, f"({EMAIL_MSGID_PEEK})")
    if status != "OK":
        return ""
    header_msg, _ = _parse_header_peek(msg_data)
    if not header_msg:
        return ""
    return (header_msg.get("Message-ID") or "").strip()


def _imap_search_candidates(imap: imaplib.IMAP4, since: str, address: str) -> list[bytes]:
    queries = [
        f'(UNSEEN SINCE {since} TO "{address}")',
        f"(UNSEEN SINCE {since})",
    ]
    for query in queries:
        try:
            status, data = imap.search(None, query)
            if status == "OK" and data and data[0]:
                ids = data[0].split()
                if ids:
                    return ids
        except imaplib.IMAP4.error:
            continue
    return []


def _extract_fetch_payload(msg_data) -> tuple[Optional[bytes], str]:
    if not msg_data:
        return None, ""
    raw = None
    flags = ""
    for part in msg_data:
        if part is None:
            continue
        if isinstance(part, tuple):
            header = part[0]
            if isinstance(header, bytes):
                flags += header.decode(errors="replace")
            elif header:
                flags += str(header)
            if len(part) > 1 and isinstance(part[1], (bytes, bytearray)) and len(part[1]) > 0:
                raw = bytes(part[1])
        elif isinstance(part, bytes):
            text = part.decode(errors="replace")
            if "FLAGS" in text:
                flags += text
    return raw, flags


def _sent_reply_to(imap: imaplib.IMAP4, message_id: str, host: str) -> bool:
    if not message_id:
        return False
    if "qq.com" in host.lower():
        return False
    mid = message_id.strip().strip("<>")
    for sent_box in ('"[Gmail]/Sent Mail"', "Sent Items", "Sent Messages"):
        try:
            status, _ = imap.select(sent_box, readonly=True)
            if status != "OK":
                continue
            status, data = imap.search(None, f'(HEADER "In-Reply-To" "{mid}")')
            if status == "OK" and data and data[0]:
                return True
            status, data = imap.search(None, f'(HEADER "References" "{mid}")')
            if status == "OK" and data and data[0]:
                return True
        except imaplib.IMAP4.error:
            continue
        finally:
            try:
                imap.select("INBOX", readonly=True)
            except imaplib.IMAP4.error:
                pass
    return False


def _process_one_sequence(
    imap: imaplib.IMAP4,
    mb: MailboxConfig,
    num: bytes,
    known_ids: set[str],
    *,
    mine: set[str],
    cutoff: datetime,
) -> tuple[Optional[dict], str]:
    """Process one IMAP sequence number. Returns (record, 'created'|'skipped'|'error')."""
    import email_classifier

    try:
        message_id = _peek_message_id(imap, num)
        if message_id and message_id in known_ids:
            return None, "skipped"

        status, msg_data = imap.fetch(num, f"({EMAIL_HEADER_PEEK} FLAGS)")
        if status != "OK":
            return None, "skipped"
        header_msg, flags = _parse_header_peek(msg_data)
        if header_msg is None:
            return None, "skipped"

        if not _headers_is_to_me(header_msg, mine):
            return None, "skipped"

        received_dt = _header_received_at(header_msg)
        if received_dt < cutoff:
            return None, "skipped"

        message_id = (
            header_msg.get("Message-ID") or f"local-{mb.key}-{num.decode()}"
        ).strip()
        if message_id in known_ids:
            return None, "skipped"

        if "\\Seen" in flags:
            return None, "skipped"

        subject = _decode_header_value(header_msg.get("Subject")) or "(无主题)"
        from_raw = _decode_header_value(header_msg.get("From"))
        sender_name, sender_email = parseaddr(from_raw)
        if not sender_name:
            sender_name = sender_email or "未知发件人"

        status, msg_data = imap.fetch(num, "(RFC822 FLAGS)")
        if status != "OK":
            return None, "skipped"
        raw, flags = _extract_fetch_payload(msg_data)
        if not raw:
            return None, "skipped"
        msg = email.message_from_bytes(raw)

        if _sent_reply_to(imap, message_id, mb.host):
            return None, "skipped"

        body = _extract_body_snippet(msg)
        received_at = received_dt.isoformat()
        enrich = email_classifier.enrich_email(
            subject=subject,
            body=body,
            sender_name=sender_name,
            sender_email=sender_email,
            use_hermes=False,
            entity_id=message_id,
        )
        open_url = build_email_open_url(
            provider=mb.provider,
            message_id=message_id,
            subject=subject,
            sender_email=sender_email,
        )
        title = subject[:120] + ("…" if len(subject) > 120 else "")
        now = datetime.now().isoformat()
        known_ids.add(message_id)
        return (
            {
                "channel": "email",
                "conv_type": "group",
                "purpose": enrich["purpose"],
                "read_status": "unread",
                "reply_status": "unreplied",
                "title": title,
                "body": body[:2000],
                "sender_name": sender_name,
                "sender_id": sender_email,
                "sender_email": sender_email,
                "chat_id": sender_email,
                "chat_name": subject[:80],
                "external_message_id": message_id,
                "is_high_priority": 0,
                "chat_mode": "email",
                "received_at": received_at,
                "classified_at": now,
                "raw_json": json.dumps(
                    {"subject": subject, "from": from_raw, "mailbox": mb.address},
                    ensure_ascii=False,
                )[:4000],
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
                "open_url": open_url,
            },
            "created",
        )
    except Exception as e:
        logger.warning("email parse failed (%s #%s): %s", mb.address, num, e)
        return None, "error"


def process_sequence_nums(
    imap: imaplib.IMAP4,
    mb: MailboxConfig,
    nums: list[bytes],
    known_ids: set[str],
    *,
    days: int = 2,
) -> tuple[list[dict], dict]:
    """Event-driven: process only given IMAP sequence numbers."""
    stats = {
        "mailbox": mb.address,
        "provider": mb.provider,
        "mode": "event",
        "fetched": len(nums),
        "header_scanned": 0,
        "created": 0,
        "skipped": 0,
        "errors": 0,
    }
    records: list[dict] = []
    cutoff = datetime.now(tz=TZ_CST) - timedelta(days=days)
    mine = mb.my_addresses()
    for num in nums:
        stats["header_scanned"] += 1
        rec, outcome = _process_one_sequence(
            imap, mb, num, known_ids, mine=mine, cutoff=cutoff
        )
        if outcome == "created" and rec:
            records.append(rec)
            stats["created"] += 1
        elif outcome == "error":
            stats["errors"] += 1
        else:
            stats["skipped"] += 1
    return records, stats


def sync_mailbox_sequences_to_board(
    conn,
    mb: MailboxConfig,
    nums: list[bytes],
    *,
    days: int = 2,
) -> dict:
    """Fetch only specified sequence numbers and insert into board."""
    known_ids = _known_email_message_ids(conn)
    imap = _connect_imap(mb)
    try:
        imap.login(mb.user, mb.password)
        imap.select("INBOX", readonly=True)
        records, stats = process_sequence_nums(imap, mb, nums, known_ids, days=days)
        now = datetime.now().isoformat()
        for rec in records:
            cid = "e" + uuid.uuid4().hex[:10]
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
                (
                    cid,
                    rec["channel"],
                    rec["conv_type"],
                    rec["purpose"],
                    rec["read_status"],
                    rec["reply_status"],
                    rec["title"],
                    rec["body"],
                    rec["sender_name"],
                    rec["sender_id"],
                    rec["sender_email"],
                    rec["chat_id"],
                    rec["chat_name"],
                    rec["external_message_id"],
                    rec["is_high_priority"],
                    rec["chat_mode"],
                    rec["received_at"],
                    rec["classified_at"],
                    rec["raw_json"],
                    now,
                    rec["board_visible"],
                    rec["hidden_reason"],
                    rec["msg_type"],
                    rec["mentions_me"],
                    rec["mentions_all"],
                    rec["quotes_me"],
                    rec["to_me"],
                    rec["in_spam"],
                    rec["ai_summary"],
                    rec["mailbox_provider"],
                    rec["mailbox_address"],
                    rec["open_url"],
                ),
            )
        conn.commit()
        return stats
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def scan_mailbox_sequences(
    mb: MailboxConfig,
    nums: list[bytes],
    known_ids: set[str],
    *,
    days: int = 2,
) -> tuple[list[dict], dict]:
    """Relay: fetch only given sequence numbers (opens own IMAP session)."""
    imap = _connect_imap(mb)
    try:
        imap.login(mb.user, mb.password)
        imap.select("INBOX", readonly=True)
        return process_sequence_nums(imap, mb, nums, known_ids, days=days)
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def scan_mailbox_new_records(
    mb: MailboxConfig,
    known_ids: set[str],
    *,
    days: int = 2,
    mode: str = "reconcile",
) -> tuple[list[dict], dict]:
    """Reconcile scan (cron): UNSEEN within window, capped by EMAIL_SCAN_LIMIT."""
    cutoff = datetime.now(tz=TZ_CST) - timedelta(days=days)
    since = cutoff.strftime("%d-%b-%Y")
    imap = _connect_imap(mb)
    try:
        imap.login(mb.user, mb.password)
        status, _ = imap.select("INBOX", readonly=True)
        if status != "OK":
            raise RuntimeError("Cannot open INBOX")
        ids = _imap_search_candidates(imap, since, mb.address)
        candidates = list(reversed(ids[-EMAIL_SCAN_LIMIT:]))
        records, stats = process_sequence_nums(imap, mb, candidates, known_ids, days=days)
        stats["mode"] = mode
        stats["fetched"] = len(ids)
        return records, stats
    except (socket.timeout, TimeoutError, OSError) as e:
        logger.warning("imap timeout/error (%s): %s", mb.address, e)
        raise
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def _sync_one_mailbox(conn, mb: MailboxConfig, days: int = 2) -> dict:
    known_ids = _known_email_message_ids(conn)
    records, stats = scan_mailbox_new_records(mb, known_ids, days=days)
    now = datetime.now().isoformat()
    for rec in records:
        cid = "e" + uuid.uuid4().hex[:10]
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
            (
                cid,
                rec["channel"],
                rec["conv_type"],
                rec["purpose"],
                rec["read_status"],
                rec["reply_status"],
                rec["title"],
                rec["body"],
                rec["sender_name"],
                rec["sender_id"],
                rec["sender_email"],
                rec["chat_id"],
                rec["chat_name"],
                rec["external_message_id"],
                rec["is_high_priority"],
                rec["chat_mode"],
                rec["received_at"],
                rec["classified_at"],
                rec["raw_json"],
                now,
                rec["board_visible"],
                rec["hidden_reason"],
                rec["msg_type"],
                rec["mentions_me"],
                rec["mentions_all"],
                rec["quotes_me"],
                rec["to_me"],
                rec["in_spam"],
                rec["ai_summary"],
                rec["mailbox_provider"],
                rec["mailbox_address"],
                rec["open_url"],
            ),
        )
    return stats


def _sync_one_mailbox_isolated(db_path: str, mb: MailboxConfig, days: int) -> dict:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    _configure_sqlite_conn(conn)
    try:
        return _sync_one_mailbox(conn, mb, days=days)
    finally:
        try:
            conn.commit()
        except Exception:
            pass
        conn.close()


def sync_email_to_board(conn, days: int = 2) -> dict:
    import feishu_im_client

    _configure_sqlite_conn(conn)
    feishu_im_client.ensure_communications_table(conn)
    migrate_email_columns(conn)

    mailboxes = list_mailbox_configs()
    stats: dict = {
        "configured": bool(mailboxes),
        "mailboxes": [mb.address for mb in mailboxes],
        "fetched": 0,
        "header_scanned": 0,
        "created": 0,
        "skipped": 0,
        "errors": 0,
        "accounts": [],
    }
    try:
        from email_relay import gmail_relay_enabled

        if gmail_relay_enabled():
            stats["gmail_via_relay"] = True
            stats["gmail_note"] = "Gmail 由美国中继 IDLE 自动同步，手动同步仅包含 QQ"
    except ImportError:
        pass
    if not mailboxes:
        seed_demo_emails(conn)
        conn.commit()
        stats["demo"] = True
        return stats

    db_path = conn.execute("PRAGMA database_list").fetchone()[2]
    parallel = len(mailboxes) > 1 and os.environ.get(
        "EMAIL_SYNC_PARALLEL", "1"
    ).strip().lower() not in ("0", "false", "no")

    if parallel:
        with ThreadPoolExecutor(max_workers=len(mailboxes)) as pool:
            futures = {
                pool.submit(_sync_one_mailbox_isolated, db_path, mb, days): mb
                for mb in mailboxes
            }
            for fut in as_completed(futures):
                mb = futures[fut]
                try:
                    one = fut.result()
                    stats["accounts"].append(one)
                    stats["fetched"] += one.get("fetched", 0)
                    stats["header_scanned"] += one.get("header_scanned", 0)
                    stats["created"] += one.get("created", 0)
                    stats["skipped"] += one.get("skipped", 0)
                    stats["errors"] += one.get("errors", 0)
                except Exception as e:
                    logger.warning("mailbox sync failed %s: %s", mb.address, e)
                    stats["accounts"].append({"mailbox": mb.address, "error": str(e)})
                    stats["errors"] += 1
    else:
        for mb in mailboxes:
            try:
                one = _sync_one_mailbox(conn, mb, days=days)
                stats["accounts"].append(one)
                stats["fetched"] += one.get("fetched", 0)
                stats["header_scanned"] += one.get("header_scanned", 0)
                stats["created"] += one.get("created", 0)
                stats["skipped"] += one.get("skipped", 0)
                stats["errors"] += one.get("errors", 0)
            except Exception as e:
                logger.warning("mailbox sync failed %s: %s", mb.address, e)
                stats["accounts"].append({"mailbox": mb.address, "error": str(e)})
                stats["errors"] += 1

    backfill = backfill_email_enrichment(conn, limit=40)
    stats["backfill"] = backfill
    conn.commit()
    return stats


def _imap_find_message_num(imap: imaplib.IMAP4, message_id: str) -> Optional[bytes]:
    mid = (message_id or "").strip().strip("<>")
    if not mid:
        return None
    for query in (
        f'(HEADER Message-ID "{mid}")',
        f'(HEADER Message-ID "<{mid}>")',
    ):
        try:
            status, data = imap.search(None, query)
            if status != "OK" or not data or not data[0]:
                continue
            ids = data[0].split()
            if ids:
                return ids[-1]
        except imaplib.IMAP4.error:
            continue
    return None


def push_email_read_status(
    message_id: str,
    read: bool,
    *,
    mailbox_address: str = "",
    mailbox_provider: str = "",
) -> dict:
    mb = find_mailbox_config(mailbox_address=mailbox_address, mailbox_provider=mailbox_provider)
    if not mb:
        return {"ok": False, "error": "IMAP 未配置或未找到对应邮箱"}
    mid = (message_id or "").strip()
    if not mid:
        return {"ok": False, "error": "缺少 Message-ID"}
    imap = _connect_imap(mb)
    try:
        imap.login(mb.user, mb.password)
        status, _ = imap.select("INBOX")
        if status != "OK":
            return {"ok": False, "error": "无法打开 INBOX"}
        num = _imap_find_message_num(imap, mid)
        if not num:
            return {"ok": False, "error": "邮箱中未找到该邮件（可能已移动或删除）"}
        flag_op = "+FLAGS" if read else "-FLAGS"
        status, _ = imap.store(num, flag_op, "\\Seen")
        if status != "OK":
            return {"ok": False, "error": "IMAP STORE 失败"}
        return {"ok": True, "error": ""}
    except imaplib.IMAP4.error as e:
        logger.warning("imap read sync failed (%s): %s", mb.address, e)
        return {"ok": False, "error": str(e)}
    except Exception as e:
        logger.warning("email read sync failed (%s): %s", mb.address, e)
        return {"ok": False, "error": str(e)}
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def seed_demo_emails(conn) -> None:
    try:
        import communication_demo_data

        communication_demo_data.seed_all(conn)
    except Exception:
        pass
