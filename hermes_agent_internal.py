"""Token auth for Hermes skill → dashboard read-only agent API (knowledge, todos, …)."""
from __future__ import annotations

import hmac
import os

HERMES_AGENT_TOKEN_HEADER = "X-Onboarding-Hermes-Agent-Token"


def token_configured() -> bool:
    return bool(_expected_token())


def _expected_token() -> str:
    return (
        os.environ.get("HERMES_AGENT_API_TOKEN")
        or os.environ.get("ONBOARDING_HERMES_AGENT_TOKEN")
        or ""
    ).strip()


def verify_token(value: str | None) -> bool:
    expected = _expected_token()
    if not expected:
        return False
    return hmac.compare_digest((value or "").strip(), expected)
