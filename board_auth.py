"""Optional password gate for the onboarding dashboard API (12h session cookie)."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger("onboarding.auth")

COOKIE_NAME = "onboarding_session"
PUBLIC_API_PATHS = frozenset({
    "/api/auth/login",
    "/api/auth/status",
    "/api/auth/logout",
    "/api/webhooks/feishu/events",
    "/api/internal/email-relay",
    "/api/internal/email-relay/known-ids",
    "/api/internal/intel/context",
    "/api/internal/intel/focus-areas",
    "/api/internal/intel/purge",
    "/api/internal/intel/items/batch",
    "/api/internal/intel/sources",
    "/api/internal/intel/sources/seed",
})
SESSION_TTL = int(os.environ.get("ONBOARDING_SESSION_SECONDS", str(12 * 3600)))

_sessions: dict[str, float] = {}
_lock = threading.Lock()
_sessions_path = Path(os.environ.get("DB_PATH", "/opt/onboarding-dashboard/data.db")).parent / ".auth_sessions.json"


def _signing_key() -> bytes:
    secret = os.environ.get("ONBOARDING_AUTH_SECRET", "").strip()
    if not secret:
        secret = os.environ.get("ONBOARDING_AUTH_PASSWORD", "onboarding-dev")
    return hashlib.sha256(secret.encode()).digest()


def is_auth_enabled() -> bool:
    return bool(os.environ.get("ONBOARDING_AUTH_PASSWORD", "").strip())


def verify_password(plain: str) -> bool:
    expected = os.environ.get("ONBOARDING_AUTH_PASSWORD", "").strip()
    if not expected:
        return False
    return hmac.compare_digest(plain, expected)


def _load_sessions() -> None:
    global _sessions
    try:
        raw = _sessions_path.read_text(encoding="utf-8")
        data = json.loads(raw)
        if isinstance(data, dict):
            now = time.time()
            _sessions = {k: float(v) for k, v in data.items() if float(v) > now}
    except OSError:
        _sessions = {}
    except (json.JSONDecodeError, TypeError, ValueError):
        logger.warning("invalid auth sessions file, starting fresh")
        _sessions = {}


def _save_sessions() -> None:
    try:
        _sessions_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = _sessions_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(_sessions), encoding="utf-8")
        tmp.replace(_sessions_path)
    except OSError as e:
        logger.warning("could not persist auth sessions: %s", e)


_load_sessions()


def create_session() -> str:
    token = secrets.token_hex(32)
    expiry = time.time() + SESSION_TTL
    with _lock:
        _sessions[token] = expiry
        _save_sessions()
    sig = hmac.new(_signing_key(), token.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{token}.{sig}"


def verify_session(cookie_val: Optional[str]) -> bool:
    if not cookie_val or "." not in cookie_val:
        return False
    token, sig = cookie_val.rsplit(".", 1)
    expected_sig = hmac.new(_signing_key(), token.encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(sig, expected_sig):
        return False
    now = time.time()
    with _lock:
        expiry = _sessions.get(token)
        if not expiry or now > expiry:
            _sessions.pop(token, None)
            _save_sessions()
            return False
    return True


def invalidate_session(cookie_val: Optional[str]) -> None:
    if not cookie_val or "." not in cookie_val:
        return
    token = cookie_val.rsplit(".", 1)[0]
    with _lock:
        _sessions.pop(token, None)
        _save_sessions()


def cookie_max_age() -> int:
    return SESSION_TTL
