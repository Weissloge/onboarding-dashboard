"""IMAP IDLE helpers — parse push signals, reconnect with backoff."""
from __future__ import annotations

import imaplib
import logging
import re
import socket
import ssl
import time
from dataclasses import dataclass
from typing import Optional

import alert_service

logger = logging.getLogger("onboarding.email_imap_idle")

# Reconnect before provider drops long-lived SSL IDLE (~15–30 min).
IDLE_TIMEOUT = int(__import__("os").environ.get("EMAIL_IDLE_TIMEOUT_SEC", "840"))
IDLE_DONE_TIMEOUT = int(__import__("os").environ.get("EMAIL_IDLE_DONE_TIMEOUT_SEC", "30"))
_EXISTS_RE = re.compile(rb"(\d+)\s+EXISTS", re.I)
_RECENT_RE = re.compile(rb"(\d+)\s+RECENT", re.I)


@dataclass
class IdleSignal:
    reason: str  # mail | timeout
    exists_count: Optional[int] = None
    recent_count: Optional[int] = None

    def new_sequence_nums(self, previous_exists: Optional[int]) -> list[bytes]:
        """Sequence numbers to fetch after EXISTS increase."""
        if self.reason != "mail" or not self.exists_count:
            return []
        if previous_exists is None or self.exists_count <= previous_exists:
            # RECENT-only or first signal — fetch last few
            n = max(self.recent_count or 1, 1)
            return [str(i).encode() for i in range(self.exists_count, max(0, self.exists_count - n), -1)]
        return [
            str(i).encode()
            for i in range(previous_exists + 1, self.exists_count + 1)
        ]


def imap_supports_idle(imap: imaplib.IMAP4) -> bool:
    try:
        typ, data = imap.capability()
        if typ != "OK" or not data:
            return False
        cap = b" ".join(data).upper()
        return b"IDLE" in cap
    except imaplib.IMAP4.error:
        return False


def get_inbox_exists_count(imap: imaplib.IMAP4) -> int:
    try:
        typ, data = imap.status("INBOX", "(MESSAGES)")
        if typ == "OK" and data:
            raw = data[0].decode(errors="replace") if isinstance(data[0], bytes) else str(data[0])
            m = re.search(r"MESSAGES\s+(\d+)", raw, re.I)
            if m:
                return int(m.group(1))
    except imaplib.IMAP4.error:
        pass
    typ, data = imap.select("INBOX", readonly=True)
    if typ == "OK" and data and data[0]:
        return int(data[0])
    return 0


def _imap_set_timeout(imap: imaplib.IMAP4, timeout: Optional[float]) -> None:
    try:
        if imap.sock is not None:
            imap.sock.settimeout(timeout)
    except Exception:
        pass


def _idle_finish(imap: imaplib.IMAP4, tag: bytes) -> None:
    """End IDLE; never raise — a dead socket after timeout is normal."""
    try:
        imap.send(b"DONE\r\n")
    except Exception as e:
        logger.debug("IDLE DONE send skipped: %s", e)
        return
    _imap_set_timeout(imap, IDLE_DONE_TIMEOUT)
    deadline = time.monotonic() + IDLE_DONE_TIMEOUT
    try:
        while time.monotonic() < deadline:
            line = imap.readline()
            if not line:
                break
            if line.startswith(tag) or line.strip() == b"DONE":
                break
    except (socket.timeout, TimeoutError, OSError, ssl.SSLError, ValueError, imaplib.IMAP4.error) as e:
        logger.debug("IDLE DONE read skipped: %s", e)
    finally:
        _imap_set_timeout(imap, None)


def idle_wait(imap: imaplib.IMAP4, timeout: int = IDLE_TIMEOUT) -> IdleSignal:
    """Block in IMAP IDLE until new mail or timeout."""
    tag = imap._new_tag()
    tag_b = tag.encode() if isinstance(tag, str) else tag
    imap.send(f"{tag} IDLE\r\n".encode())
    resp = imap.readline()
    if not resp.startswith(b"+"):
        return IdleSignal("timeout")
    exists_count: Optional[int] = None
    recent_count: Optional[int] = None
    reason = "timeout"
    _imap_set_timeout(imap, timeout)
    try:
        while True:
            line = imap.readline()
            if not line:
                break
            m = _EXISTS_RE.search(line)
            if m:
                exists_count = int(m.group(1))
                reason = "mail"
            m2 = _RECENT_RE.search(line)
            if m2:
                recent_count = int(m2.group(1))
                reason = "mail"
    except (socket.timeout, TimeoutError):
        pass
    except (OSError, ssl.SSLError, ValueError, imaplib.IMAP4.error) as e:
        # Provider closed the long-lived IDLE socket — treat as reconnect, not hard failure.
        logger.debug("IDLE read ended: %s", e)
        reason = "timeout"
    finally:
        _imap_set_timeout(imap, None)
    _idle_finish(imap, tag_b)
    return IdleSignal(reason, exists_count=exists_count, recent_count=recent_count)


class MailboxWatchRetry(alert_service.RetryState):
    """Per-mailbox retry tracker for IDLE workers."""

    def __init__(self, mailbox_address: str, *, app: str = "工作看板") -> None:
        super().__init__(app=app, component=f"邮件IDLE·{mailbox_address}")
