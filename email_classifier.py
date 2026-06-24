"""Email summary + purpose classification (Hermes skill or rules)."""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Optional

import hermes_client

logger = logging.getLogger("onboarding.email")

EMAIL_PURPOSES = ("notify", "consult", "marketing", "task", "unclassified")
JSON_RE = re.compile(r"\{[^{}]*\"purpose\"[^{}]*\"summary\"[^{}]*\}", re.DOTALL)

MARKETING_KW = (
    "促销", "优惠", "折扣", "限时", "抢购", "营销", "广告", "订阅", "退订",
    "unsubscribe", "newsletter", "coupon", "promotion", "sale", "offer",
    "会员专享", "免费领取", "点击领取",
)
CONSULT_KW = ("?", "？", "请问", "咨询", "请教", "能否", "可以吗", "怎么", "为什么", "是否")
TASK_KW = ("请完成", "请提交", "任务", "待办", "指派", "修复", "实现", "交付", "工单", "deadline", "截止")
NOTIFY_KW = ("通知", "公告", "提醒", "审批", "已通过", "已拒绝", "会议", "变更", "验证码", "账单", "发票")


def _normalize_enrich(data: dict) -> dict:
    purpose = data.get("purpose")
    if purpose not in EMAIL_PURPOSES:
        purpose = "unclassified"
    summary = str(data.get("summary") or "").strip()
    summary = re.sub(r"\s+", " ", summary)[:120]
    return {"purpose": purpose, "summary": summary}


def _parse_email_enrich(text: str) -> Optional[dict]:
    if not text:
        return None
    text = text.strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict) and data.get("purpose"):
            return _normalize_enrich(data)
    except json.JSONDecodeError:
        pass
    match = JSON_RE.search(text)
    if match:
        try:
            data = json.loads(match.group(0))
            if data.get("purpose"):
                return _normalize_enrich(data)
        except json.JSONDecodeError:
            pass
    return None


def _run_hermes_enrich(payload: dict) -> Optional[dict]:
    if os.environ.get("HERMES_CLASSIFY_DISABLED", "").strip().lower() in ("1", "true", "yes"):
        return None
    instruction = (
        "输入 JSON：\n"
        + json.dumps(payload, ensure_ascii=False)
        + "\n\n请按 SKILL 要求输出一行 JSON。"
    )
    answer, _ = hermes_client.run_headless_skill(
        "onboarding-email-enrich",
        instruction,
        timeout=180,
        prefer_stream=True,
        context_suffix="email-enrich",
    )
    parsed = _parse_email_enrich(answer)
    if parsed:
        parsed["classifier"] = "hermes"
    return parsed


def summarize_email_rules(*, subject: str, body: str, max_len: int = 120) -> str:
    text = re.sub(r"\s+", " ", (body or "").strip())
    subj = re.sub(r"\s+", " ", (subject or "").strip())
    if not text:
        return (subj[:max_len] + ("…" if len(subj) > max_len else "")) if subj else "（无正文）"
    for sep in ("。", "！", "？", "\n", ". ", "! ", "? "):
        idx = text.find(sep)
        if idx >= 10:
            text = text[: idx + len(sep)].strip()
            break
    if subj and subj not in text and len(text) + len(subj) + 2 <= max_len:
        text = f"{subj}：{text}"
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text


def classify_email_rules(*, subject: str, body: str, sender_name: str = "", sender_email: str = "") -> str:
    blob = f"{subject} {body} {sender_name} {sender_email}".lower()
    if any(k.lower() in blob for k in MARKETING_KW):
        return "marketing"
    if any(k in blob for k in CONSULT_KW):
        return "consult"
    if any(k in blob for k in TASK_KW):
        return "task"
    if any(k in blob for k in NOTIFY_KW):
        return "notify"
    return "unclassified"


def enrich_email(
    *,
    subject: str,
    body: str,
    sender_name: str = "",
    sender_email: str = "",
    use_hermes: Optional[bool] = None,
    entity_id: str = "",
) -> dict:
    payload = {
        "subject": (subject or "")[:500],
        "body": (body or "")[:2000],
        "sender_name": sender_name or "",
        "sender_email": sender_email or "",
    }
    rules_out = {
        "purpose": classify_email_rules(**payload),
        "summary": summarize_email_rules(subject=subject, body=body),
        "classifier": "rules",
    }
    if use_hermes is None:
        use_hermes = os.environ.get("EMAIL_ENRICH_HERMES_SYNC", "").strip().lower() in (
            "1",
            "true",
            "yes",
        )
    if not use_hermes:
        _emit_enrich_capture(payload, rules_out, entity_id)
        return rules_out
    hermes = _run_hermes_enrich(payload)
    if hermes and hermes.get("summary"):
        if hermes.get("purpose") not in EMAIL_PURPOSES:
            hermes["purpose"] = classify_email_rules(**payload)
        hermes.setdefault("classifier", "hermes")
        _emit_enrich_capture(payload, hermes, entity_id)
        return hermes
    if hermes and hermes.get("purpose"):
        hermes["summary"] = summarize_email_rules(subject=subject, body=body)
        hermes.setdefault("classifier", "hermes")
        _emit_enrich_capture(payload, hermes, entity_id)
        return hermes
    fallback = {
        "purpose": classify_email_rules(**payload),
        "summary": summarize_email_rules(subject=subject, body=body),
        "classifier": "rules",
    }
    _emit_enrich_capture(payload, fallback, entity_id)
    return fallback


def _emit_enrich_capture(payload: dict, result: dict, entity_id: str = "") -> None:
    try:
        import hashlib

        import memory_capture

        eid = (entity_id or "").strip()
        if not eid:
            raw = f"{payload.get('sender_email', '')}:{payload.get('subject', '')[:80]}"
            eid = hashlib.sha256(raw.encode()).hexdigest()[:12]
        memory_capture.capture_email_enrich(
            entity_id=eid,
            subject=payload.get("subject") or "",
            sender_name=payload.get("sender_name") or "",
            sender_email=payload.get("sender_email") or "",
            purpose=result.get("purpose") or "unclassified",
            summary=result.get("summary") or "",
            classifier=result.get("classifier") or "rules",
            body=payload.get("body") or "",
        )
    except Exception as e:
        logger.debug("memory capture email enrich skipped: %s", e)
