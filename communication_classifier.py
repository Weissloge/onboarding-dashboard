"""Classify inbound messages — Hermes native skill invocation or rule fallback."""
import json
import logging
import os
import re
from typing import Optional

import hermes_client

logger = logging.getLogger("onboarding.communication")

PURPOSES = ("notify", "task", "consult", "unclassified", "marketing")
LINK_CONFIDENCES = ("high", "medium", "low", "none")
JSON_RE = re.compile(r"\{[^{}]*\"purpose\"[^{}]*\}", re.DOTALL)


def _normalize_classification(data: dict) -> dict:
    purpose = data.get("purpose")
    if purpose not in PURPOSES:
        purpose = "unclassified"
    link_conf = data.get("link_confidence") or "none"
    if link_conf not in LINK_CONFIDENCES:
        link_conf = "none"
    todo_id = data.get("todo_id") or None
    goal_id = data.get("goal_id") or None
    if todo_id:
        goal_id = None
    return {
        "purpose": purpose,
        "is_high_priority": bool(data.get("is_high_priority")),
        "todo_id": todo_id,
        "goal_id": goal_id,
        "link_confidence": link_conf,
        "link_reason": str(data.get("link_reason") or "")[:200],
        "reason": str(data.get("reason") or data.get("link_reason") or "")[:80],
    }


def _parse_classification(text: str) -> Optional[dict]:
    if not text:
        return None
    text = text.strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict) and data.get("purpose") in PURPOSES:
            return _normalize_classification(data)
    except json.JSONDecodeError:
        pass
    match = JSON_RE.search(text)
    if match:
        try:
            data = json.loads(match.group(0))
            if data.get("purpose") in PURPOSES:
                return _normalize_classification(data)
        except json.JSONDecodeError:
            pass
    return None


def _run_hermes_prompt(payload: dict) -> Optional[dict]:
    """Native /onboarding-communication-purpose skill turn (not raw SKILL embed)."""
    if os.environ.get("HERMES_CLASSIFY_DISABLED", "").strip().lower() in ("1", "true", "yes"):
        return None
    instruction = (
        "输入 JSON：\n"
        + json.dumps(payload, ensure_ascii=False)
        + "\n\n请按 SKILL 要求输出一行 JSON。"
    )
    answer, _ = hermes_client.run_headless_skill(
        "onboarding-communication-purpose",
        instruction,
        timeout=180,
        prefer_stream=True,
        context_suffix="classify",
    )
    result = _parse_classification(answer)
    if result:
        result["classifier"] = "hermes"
    return result


def classify_via_hermes(
    *,
    channel: str,
    chat_mode: str,
    chat_name: str,
    sender_name: str,
    text: str,
) -> Optional[dict]:
    """Legacy single-message entry (fallback)."""
    return _run_hermes_prompt(
        {
            "channel": channel,
            "chat_mode": chat_mode,
            "chat_name": chat_name,
            "sender_name": sender_name,
            "text": (text or "")[:2000],
            "current_round": [{"sender": sender_name, "text": (text or "")[:500], "at": ""}],
            "previous_round": [],
            "candidate_todos": [],
            "candidate_goals": [],
        }
    )


def classify_round_via_hermes(
    *,
    channel: str,
    chat_id: str,
    chat_name: str,
    current_round: list,
    previous_round: list,
    candidate_todos: list,
    candidate_goals: list,
    initiator_name: str = "",
) -> Optional[dict]:
    return _run_hermes_prompt(
        {
            "channel": channel,
            "chat_id": chat_id,
            "chat_name": chat_name,
            "initiator_name": initiator_name,
            "current_round": current_round,
            "previous_round": previous_round or [],
            "candidate_todos": candidate_todos[:80],
            "candidate_goals": candidate_goals[:80],
        }
    )


def _round_text_blob(current_round: list) -> str:
    return " ".join(
        (m.get("text") or "") for m in current_round if isinstance(m, dict)
    ).lower()


def classify_round_via_rules(
    *,
    current_round: list,
    previous_round: list,
    candidate_todos: list,
    candidate_goals: list,
    chat_mode: str = "group",
) -> dict:
    blob = _round_text_blob(current_round)
    if previous_round:
        blob += " " + _round_text_blob(previous_round)

    if any(k in blob for k in ("?", "？", "请问", "咨询", "请教", "能否", "怎么")):
        purpose = "consult"
    elif any(k in blob for k in ("请完成", "任务", "待办", "指派", "修复", "交付")):
        purpose = "task"
    elif any(k in blob for k in ("通知", "公告", "提醒", "审批", "会议")):
        purpose = "notify"
    else:
        purpose = "unclassified"

    todo_id = None
    goal_id = None
    link_confidence = "none"
    link_reason = "rule-based"

    for todo in candidate_todos:
        title = (todo.get("title") or "").strip()
        if len(title) >= 4 and title.lower() in blob:
            todo_id = todo.get("id")
            link_confidence = "medium"
            link_reason = "title match in round"
            break

    if not todo_id:
        for goal in candidate_goals:
            title = (goal.get("title") or "").strip()
            if len(title) >= 4 and title.lower() in blob:
                goal_id = goal.get("id")
                link_confidence = "low"
                link_reason = "goal title match"
                break

    return {
        "purpose": purpose,
        "is_high_priority": False,
        "todo_id": todo_id,
        "goal_id": goal_id,
        "link_confidence": link_confidence,
        "link_reason": link_reason,
        "reason": "rule-based",
        "classifier": "rules",
    }


def classify_round(
    *,
    channel: str = "feishu",
    chat_id: str = "",
    chat_name: str = "",
    current_round: list,
    previous_round: Optional[list] = None,
    candidate_todos: Optional[list] = None,
    candidate_goals: Optional[list] = None,
    initiator_name: str = "",
    chat_mode: str = "p2p",
) -> dict:
    todos = candidate_todos or []
    goals = candidate_goals or []
    prev = previous_round or []
    hermes = classify_round_via_hermes(
        channel=channel,
        chat_id=chat_id,
        chat_name=chat_name,
        current_round=current_round,
        previous_round=prev,
        candidate_todos=todos,
        candidate_goals=goals,
        initiator_name=initiator_name,
    )
    if hermes:
        return hermes
    return classify_round_via_rules(
        current_round=current_round,
        previous_round=prev,
        candidate_todos=todos,
        candidate_goals=goals,
        chat_mode=chat_mode,
    )


def classify_via_rules(
    *,
    chat_mode: str,
    chat_name: str,
    sender_name: str,
    text: str,
    sender_type: str = "user",
) -> dict:
    blob = f"{chat_name} {sender_name} {text}".lower()
    is_bot = sender_type == "app" or any(
        k in blob for k in ("机器人", "助手", "bot", "公众号", "通知", "系统消息")
    )
    is_high_priority = False
    if chat_mode == "p2p" and not is_bot:
        urgent = any(k in blob for k in ("紧急", "尽快", "马上", "今天务必", "blocking", "阻塞"))
        taskish = any(k in blob for k in ("请", "麻烦", "帮忙", "deadline", "ddl", "截止"))
        is_high_priority = urgent and taskish

    if any(k in blob for k in ("?", "？", "请问", "咨询", "请教", "能否", "可以吗", "怎么", "为什么")):
        purpose = "consult"
    elif any(k in blob for k in ("请完成", "请提交", "任务", "待办", "指派", "修复", "实现", "交付", "工单")):
        purpose = "task"
    elif any(k in blob for k in ("通知", "公告", "提醒", "审批", "已通过", "已拒绝", "会议", "变更")):
        purpose = "notify"
    else:
        purpose = "unclassified"

    return {
        "purpose": purpose,
        "is_high_priority": is_high_priority,
        "todo_id": None,
        "goal_id": None,
        "link_confidence": "none",
        "link_reason": "",
        "reason": "rule-based",
        "classifier": "rules",
    }


def classify_message(
    *,
    channel: str = "feishu",
    chat_mode: str = "group",
    chat_name: str = "",
    sender_name: str = "",
    sender_type: str = "user",
    text: str = "",
    candidate_todos: Optional[list] = None,
    candidate_goals: Optional[list] = None,
) -> dict:
    todos = candidate_todos or []
    goals = candidate_goals or []
    hermes = classify_via_hermes(
        channel=channel,
        chat_mode=chat_mode,
        chat_name=chat_name,
        sender_name=sender_name,
        text=text,
    )
    if hermes:
        if not hermes.get("todo_id") and not hermes.get("goal_id") and (todos or goals):
            rules = classify_round_via_rules(
                current_round=[{"sender": sender_name, "text": text[:500]}],
                previous_round=[],
                candidate_todos=todos,
                candidate_goals=goals,
                chat_mode=chat_mode,
            )
            if rules.get("todo_id") or rules.get("goal_id"):
                hermes["todo_id"] = rules.get("todo_id")
                hermes["goal_id"] = rules.get("goal_id")
                hermes["link_confidence"] = rules.get("link_confidence") or hermes.get("link_confidence")
        return hermes
    return classify_round_via_rules(
        current_round=[{"sender": sender_name, "text": text[:500]}],
        previous_round=[],
        candidate_todos=todos,
        candidate_goals=goals,
        chat_mode=chat_mode,
    )
