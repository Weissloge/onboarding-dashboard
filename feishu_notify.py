"""飞书运维通知 — Hermes 审批受阻 / 后台任务失败时提醒操作者."""
from __future__ import annotations

import json
import logging
import os
from typing import Optional

import feishu_client

logger = logging.getLogger("onboarding.feishu_notify")

_ALERT_ENABLED = os.environ.get("ONBOARDING_FEISHU_ALERTS", "1").strip().lower() not in (
    "0",
    "false",
    "no",
    "off",
)


def _target_open_id() -> str:
    return os.environ.get("FEISHU_TARGET_OPEN_ID", "").strip()


def send_operator_text(title: str, body: str, *, force: bool = False) -> bool:
    """Send a text IM to FEISHU_TARGET_OPEN_ID. Returns True if sent."""
    import alert_service

    if not force and not _ALERT_ENABLED:
        return False
    open_id = _target_open_id()
    if not open_id:
        logger.debug("FEISHU_TARGET_OPEN_ID unset — skip alert: %s", title)
        return False
    text = f"【{title.strip()}】\n{body.strip()}".strip()
    if len(text) > 4000:
        text = text[:3997] + "..."
    try:
        token = feishu_client.get_tenant_access_token()
        payload = {
            "receive_id": open_id,
            "msg_type": "text",
            "content": json.dumps({"text": text}, ensure_ascii=False),
        }
        feishu_client.feishu_req(
            "POST",
            "/im/v1/messages",
            token=token,
            query={"receive_id_type": "open_id"},
            body=payload,
        )
        return True
    except Exception as e:
        logger.warning("feishu operator alert failed: %s", e)
        return False


def send_app_alert(app: str, title: str, body: str, *, incident_key: str = "") -> bool:
    """Generic app alert — prefer alert_service.send_alert for new code."""
    import alert_service

    return alert_service.send_alert(
        app=app, title=title, body=body, incident_key=incident_key
    )


def notify_hermes_blocked(context: str, detail: str) -> bool:
    """User-visible + Feishu when Hermes denied/blocked a command."""
    msg = (detail or "").strip()
    if not msg:
        return False
    return send_operator_text("看板 · Hermes 审批受阻", f"{context}\n\n{msg}")


def extract_blocked_message(text: str) -> Optional[str]:
    """Return user-facing reason if Hermes answer indicates approval block."""
    raw = (text or "").strip()
    if not raw:
        return None
    upper = raw.upper()
    markers = (
        "BLOCKED:",
        "BLOCKED (HARDLINE):",
        "USER DENIED",
        "SMART APPROVAL",
        "WITHOUT A USER PRESENT TO APPROVE",
        "DO NOT RETRY",
    )
    if any(m in upper for m in markers):
        # Prefer first line with BLOCKED
        for line in raw.splitlines():
            if "BLOCKED" in line.upper() or "denied" in line.lower():
                return line.strip()[:500]
        return raw[:500]
    return None
