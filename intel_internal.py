"""Token auth for Hermes skill → dashboard internal intel API."""
from __future__ import annotations

import hmac
import os


INTEL_TOKEN_HEADER = "X-Onboarding-Intel-Token"


def token_configured() -> bool:
    return bool(_expected_token())


def _expected_token() -> str:
    return (
        os.environ.get("INTEL_API_TOKEN")
        or os.environ.get("ONBOARDING_INTERNAL_TOKEN")
        or ""
    ).strip()


def verify_token(value: str | None) -> bool:
    expected = _expected_token()
    if not expected:
        return False
    return hmac.compare_digest((value or "").strip(), expected)
