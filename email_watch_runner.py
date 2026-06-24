"""Shared IMAP IDLE watch loop — event-driven fetch + backoff reconnect."""
from __future__ import annotations

import imaplib
import logging
import socket
import ssl
import time
from typing import Callable, Optional

import email_imap_idle as imap_idle

logger = logging.getLogger("onboarding.email_watch")


def _imap_close(imap: imaplib.IMAP4) -> None:
    try:
        imap.logout()
    except Exception:
        try:
            if imap.sock is not None:
                imap.sock.close()
        except Exception:
            pass


def _imap_keepalive(imap: imaplib.IMAP4) -> None:
    try:
        imap.noop()
    except Exception as e:
        raise RuntimeError(f"IMAP NOOP failed: {e}") from e


def run_mailbox_idle_loop(
    mb,
    *,
    app: str,
    on_sequences: Callable[[list[bytes]], None],
    on_reconcile: Optional[Callable[[], None]] = None,
) -> None:
    """IDLE push → fetch only new sequence nums. Connection errors → backoff + Feishu alert."""
    retry = imap_idle.MailboxWatchRetry(mb.address, app=app)
    last_exists: Optional[int] = None

    while True:
        imap = None
        try:
            import email_client

            imap = email_client._connect_imap(mb)
            imap.login(mb.user, mb.password)
            imap.select("INBOX", readonly=True)
            if last_exists is None:
                last_exists = imap_idle.get_inbox_exists_count(imap)

            if not imap_idle.imap_supports_idle(imap):
                raise RuntimeError("IMAP IDLE not supported")

            _imap_keepalive(imap)
            signal = imap_idle.idle_wait(imap)
            retry.record_success()

            if signal.reason == "mail":
                nums = signal.new_sequence_nums(last_exists)
                if signal.exists_count is not None:
                    last_exists = signal.exists_count
                if nums:
                    logger.info(
                        "%s: IDLE push → fetch %d message(s)",
                        mb.address,
                        len(nums),
                    )
                    on_sequences(nums)
            elif signal.reason == "timeout" and on_reconcile:
                logger.info("%s: IDLE keepalive reconnect", mb.address)
                on_reconcile()

        except (
            socket.timeout,
            TimeoutError,
            OSError,
            ssl.SSLError,
            ValueError,
            imaplib.IMAP4.error,
            RuntimeError,
        ) as e:
            sleep_sec = retry.record_failure(e)
            time.sleep(sleep_sec)
        finally:
            if imap is not None:
                _imap_close(imap)
                imap = None
