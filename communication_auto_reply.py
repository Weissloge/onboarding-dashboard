"""
Consult auto-reply — Hermes skill + headless guard + send-first / audit-after.

Flow:
  1. Round closes → classify (purpose=consult)
  2. is_eligible_for_auto_reply()
  3. run_headless_skill(onboarding-communication-auto-reply)
  4. Send Feishu text to chat_id
  5. Persist reply_body + audit_status=pending
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime
from typing import Any, Optional

import hermes_client

logger = logging.getLogger("onboarding.auto_reply")

JSON_RE = re.compile(r"\{[^{}]*\"should_auto_reply\"[^{}]*\}", re.DOTALL)
AUTO_REPLY_PREFIX = "【自动回复】"

AUTO_REPLY_CONFIG: dict[str, Any] = {
    "enabled": os.environ.get("COMM_AUTO_REPLY_ENABLED", "").strip().lower()
    in ("1", "true", "yes"),
    "allowed_conv_types": ["p2p", "group"],
    "excluded_conv_types": ["high_priority_p2p"],
    "allowed_purposes": ["consult"],
    "skill_name": "onboarding-communication-auto-reply",
    "require_audit_before_send": False,
    "hermes_timeout": int(os.environ.get("COMM_AUTO_REPLY_TIMEOUT", "600") or 600),
    "dry_run": os.environ.get("COMM_AUTO_REPLY_DRY_RUN", "").strip().lower()
    in ("1", "true", "yes"),
}

AUTO_REPLY_FLAGS = ("none", "eligible", "skipped")
AUDIT_STATUSES = ("none", "pending", "approved", "rejected", "sent")


def get_auto_reply_config() -> dict[str, Any]:
    return dict(AUTO_REPLY_CONFIG)


def _is_addressed_to_me(row: dict) -> bool:
    if bool(row.get("mentions_me")) or bool(row.get("quotes_me")):
        return True
    if bool(row.get("to_me")):
        return True
    conv = row.get("conv_type") or ""
    if conv == "high_priority_p2p":
        return True
    return False


def is_eligible_for_auto_reply(row: dict) -> bool:
    if not AUTO_REPLY_CONFIG.get("enabled"):
        return False
    conv = row.get("conv_type") or ""
    if conv in AUTO_REPLY_CONFIG.get("excluded_conv_types", []):
        return False
    allowed_conv = AUTO_REPLY_CONFIG.get("allowed_conv_types") or []
    if allowed_conv and conv not in allowed_conv:
        return False
    purpose = row.get("purpose") or ""
    allowed_purpose = AUTO_REPLY_CONFIG.get("allowed_purposes") or []
    if allowed_purpose and purpose not in allowed_purpose:
        return False
    if bool(row.get("is_high_priority")):
        return False
    if _is_addressed_to_me(row):
        return False
    audit = (row.get("audit_status") or "none").strip()
    if audit not in ("none", "", "pending") and audit != "none":
        if audit in ("approved", "rejected", "sent"):
            return False
    if (row.get("reply_status") or "") == "replied":
        return False
    return True


def _format_reply_body(draft: str) -> str:
    text = (draft or "").strip()
    if not text:
        return ""
    if text.startswith("自动回复") or text.startswith(AUTO_REPLY_PREFIX):
        return text[:2000]
    return f"{AUTO_REPLY_PREFIX}\n{text}"[:2000]


def _parse_skill_result(text: str) -> Optional[dict]:
    if not text:
        return None
    raw = text.strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\s*```\s*$", "", raw).strip()
    try:
        data = json.loads(raw)
        if isinstance(data, dict) and "should_auto_reply" in data:
            return data
    except json.JSONDecodeError:
        pass
    needle = '"should_auto_reply"'
    idx = raw.find(needle)
    if idx >= 0:
        start = raw.rfind("{", 0, idx)
        if start >= 0:
            depth = 0
            for i in range(start, len(raw)):
                ch = raw[i]
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            data = json.loads(raw[start : i + 1])
                            if isinstance(data, dict) and "should_auto_reply" in data:
                                return data
                        except json.JSONDecodeError:
                            pass
                        break
    match = JSON_RE.search(raw)
    if match:
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            pass
    return None


def _fetch_prior_audits(conn, limit: int = 5) -> list[dict]:
    rows = conn.execute(
        """
        SELECT title, body, auto_reply_draft, reply_body, audit_status, audit_note
        FROM communications
        WHERE COALESCE(reply_body, auto_reply_draft, '') != ''
          AND COALESCE(reply_is_auto, 0) = 1
        ORDER BY received_at DESC
        LIMIT ?
        """,
        (max(1, min(limit, 10)),),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        out.append(
            {
                "question": (d.get("title") or d.get("body") or "")[:200],
                "sent_body": (d.get("reply_body") or d.get("auto_reply_draft") or "")[:500],
                "audit_status": d.get("audit_status") or "none",
                "audit_note": (d.get("audit_note") or "")[:200],
            }
        )
    return out


def _build_skill_payload(
    conn,
    *,
    round_row: dict,
    current_round: list[dict],
    previous_round: list[dict],
    classification: dict,
) -> dict:
    import communication_rounds

    candidates = communication_rounds.fetch_link_candidates(conn)
    sample = current_round[0] if current_round else {}
    conv_type = round_row.get("conv_type") or sample.get("conv_type") or "group"
    return {
        "current_round": current_round,
        "previous_round": previous_round,
        "classification": {
            "purpose": classification.get("purpose"),
            "is_high_priority": bool(classification.get("is_high_priority")),
            "todo_id": classification.get("todo_id"),
            "goal_id": classification.get("goal_id"),
            "link_confidence": classification.get("link_confidence") or "none",
            "reason": classification.get("reason") or "",
        },
        "chat_name": round_row.get("chat_name") or "",
        "channel": round_row.get("channel") or "feishu",
        "initiator_name": round_row.get("initiator_name") or "",
        "conv_type": conv_type,
        "is_addressed_to_me": False,
        "prior_audits": _fetch_prior_audits(conn),
        "candidate_todos": candidates.get("todos") or [],
        "candidate_goals": candidates.get("goals") or [],
    }


def generate_draft_via_hermes(payload: dict) -> Optional[dict]:
    instruction = (
        "输入 JSON：\n"
        + json.dumps(payload, ensure_ascii=False)
        + "\n\n请按 SKILL 要求输出一行 JSON。"
    )
    answer, _ = hermes_client.run_headless_skill(
        AUTO_REPLY_CONFIG["skill_name"],
        instruction,
        timeout=AUTO_REPLY_CONFIG.get("hermes_timeout") or 600,
        prefer_stream=True,
        context_suffix="auto-reply",
    )
    return _parse_skill_result(answer or "")


def send_feishu_chat_text(chat_id: str, text: str) -> bool:
    if not chat_id or not text.strip():
        return False
    if AUTO_REPLY_CONFIG.get("dry_run"):
        logger.info("auto-reply dry-run skip feishu send chat=%s", chat_id[:12])
        return True
    try:
        import feishu_client

        token = feishu_client.get_user_access_token()
        body = {
            "receive_id": chat_id,
            "msg_type": "text",
            "content": json.dumps({"text": text[:4000]}, ensure_ascii=False),
        }
        feishu_client.feishu_req(
            "POST",
            "/im/v1/messages",
            token=token,
            query={"receive_id_type": "chat_id"},
            body=body,
        )
        return True
    except Exception as e:
        logger.warning("feishu auto-reply send failed chat=%s: %s", chat_id[:12], e)
        return False


def _apply_auto_reply_to_round(
    conn,
    round_id: str,
    *,
    draft: str,
    skill_meta: Optional[dict] = None,
    sent: bool,
) -> None:
    body = _format_reply_body(draft)
    now = datetime.now().isoformat()
    meta_json = ""
    if skill_meta:
        try:
            meta_json = json.dumps(skill_meta, ensure_ascii=False)[:2000]
        except (TypeError, ValueError):
            meta_json = ""
    conn.execute(
        """
        UPDATE communications SET
            auto_reply_flag='eligible',
            auto_reply_draft=?,
            reply_body=?,
            reply_is_auto=1,
            reply_status=?,
            audit_status='pending',
            audit_note=COALESCE(audit_note, ''),
            updated_at=?
        WHERE conversation_round_id=?
        """,
        (
            draft[:2000],
            body,
            "replied" if sent else "unreplied",
            now,
            round_id,
        ),
    )


def _capture_auto_reply_event(
    round_id: str,
    rnd: dict,
    *,
    skipped: bool = False,
    skip_reason: str = "",
    sent: bool = False,
    draft: str = "",
    confidence: Any = None,
    incoming_messages: Optional[list] = None,
) -> None:
    try:
        import memory_capture

        chat_label = rnd.get("chat_name") or rnd.get("chat_id") or round_id
        memory_capture.capture_auto_reply(
            round_id=round_id,
            chat_label=chat_label,
            sent=sent,
            draft=draft,
            confidence=confidence,
            skipped=skipped,
            skip_reason=skip_reason,
            incoming_messages=incoming_messages,
        )
    except Exception as e:
        logger.debug("memory capture auto_reply skipped: %s", e)


def try_auto_reply_for_round(
    conn,
    round_id: str,
    classification: dict,
) -> Optional[dict]:
    """After classify_and_link_round — maybe invoke Hermes and send."""
    if not AUTO_REPLY_CONFIG.get("enabled"):
        return None
    if (classification.get("purpose") or "") != "consult":
        return None

    import communication_rounds

    row = conn.execute(
        "SELECT * FROM conversation_rounds WHERE id=?", (round_id,)
    ).fetchone()
    if not row:
        return None
    rnd = dict(row)
    current_msgs = communication_rounds._round_messages(conn, round_id)
    sample = conn.execute(
        "SELECT * FROM communications WHERE conversation_round_id=? ORDER BY received_at DESC LIMIT 1",
        (round_id,),
    ).fetchone()
    if not sample:
        return None
    sample = dict(sample)
    if not is_eligible_for_auto_reply(sample):
        conn.execute(
            "UPDATE communications SET auto_reply_flag='skipped', updated_at=datetime('now') WHERE conversation_round_id=?",
            (round_id,),
        )
        _capture_auto_reply_event(
            round_id,
            rnd,
            skipped=True,
            skip_reason="不符合自动回复条件",
            incoming_messages=current_msgs,
        )
        return {"skipped": True, "reason": "not_eligible"}

    prev_msgs: list[dict] = []
    if rnd.get("prev_round_id"):
        prev_msgs = communication_rounds._round_messages(conn, rnd["prev_round_id"])
    payload = _build_skill_payload(
        conn,
        round_row=rnd,
        current_round=communication_rounds._format_round_for_skill(current_msgs),
        previous_round=communication_rounds._format_round_for_skill(prev_msgs),
        classification=classification,
    )
    skill_out = generate_draft_via_hermes(payload)
    if not skill_out:
        logger.warning("auto-reply skill returned no JSON round=%s", round_id)
        return {"error": "no_skill_output"}
    if not skill_out.get("should_auto_reply"):
        conn.execute(
            "UPDATE communications SET auto_reply_flag='skipped', updated_at=datetime('now') WHERE conversation_round_id=?",
            (round_id,),
        )
        _capture_auto_reply_event(
            round_id,
            rnd,
            skipped=True,
            skip_reason=skill_out.get("skip_reason") or "模型判定不宜自动回复",
            incoming_messages=current_msgs,
        )
        return {"skipped": True, "reason": skill_out.get("skip_reason") or "skill_declined"}

    draft = str(skill_out.get("draft") or "").strip()
    if not draft:
        return {"error": "empty_draft"}

    chat_id = (rnd.get("chat_id") or sample.get("chat_id") or "").strip()
    reply_text = _format_reply_body(draft)
    sent = send_feishu_chat_text(chat_id, reply_text)
    _apply_auto_reply_to_round(
        conn,
        round_id,
        draft=draft,
        skill_meta={
            "confidence": skill_out.get("confidence"),
            "citations": skill_out.get("citations"),
            "research_notes": skill_out.get("research_notes"),
            "sent": sent,
        },
        sent=sent,
    )
    _capture_auto_reply_event(
        round_id,
        rnd,
        sent=sent,
        draft=draft,
        confidence=skill_out.get("confidence"),
        incoming_messages=current_msgs,
    )
    return {"ok": True, "sent": sent, "round_id": round_id, "confidence": skill_out.get("confidence")}


def on_communication_created(conn, comm_id: str) -> None:
    """Mark auto_reply_flag; generation runs on round close via try_auto_reply_for_round."""
    row = conn.execute(
        "SELECT * FROM communications WHERE id=?", (comm_id,)
    ).fetchone()
    if not row:
        return
    data = dict(row)
    flag = "eligible" if is_eligible_for_auto_reply(data) else "skipped"
    if flag == "skipped" and not AUTO_REPLY_CONFIG.get("enabled"):
        flag = "none"
    conn.execute(
        "UPDATE communications SET auto_reply_flag=?, updated_at=datetime('now') WHERE id=?",
        (flag, comm_id),
    )


def enqueue_draft_generation(conn, comm_id: str) -> None:
    row = conn.execute(
        "SELECT conversation_round_id FROM communications WHERE id=?", (comm_id,)
    ).fetchone()
    if not row or not row[0]:
        raise ValueError("communication has no conversation_round_id")
    rnd = conn.execute(
        "SELECT * FROM conversation_rounds WHERE id=?", (row[0],)
    ).fetchone()
    if not rnd:
        raise ValueError("round not found")
    classification = {
        "purpose": rnd["purpose"],
        "is_high_priority": bool(rnd["is_high_priority"]),
        "todo_id": rnd["todo_id"],
        "goal_id": rnd["goal_id"],
        "link_confidence": rnd["link_confidence"],
        "reason": rnd["link_reason"],
    }
    try_auto_reply_for_round(conn, row[0], classification)


def send_approved_reply(conn, comm_id: str, token: Optional[str] = None) -> None:
    """Legacy — send-first flow already sent; kept for audit retry."""
    row = conn.execute(
        "SELECT * FROM communications WHERE id=?", (comm_id,)
    ).fetchone()
    if not row:
        raise LookupError("communication not found")
    data = dict(row)
    if (data.get("reply_status") or "") == "replied":
        return
    draft = data.get("auto_reply_draft") or data.get("reply_body") or ""
    chat_id = (data.get("chat_id") or "").strip()
    if send_feishu_chat_text(chat_id, _format_reply_body(draft)):
        conn.execute(
            """
            UPDATE communications SET reply_status='replied', reply_body=?, reply_is_auto=1,
            updated_at=datetime('now') WHERE id=?
            """,
            (_format_reply_body(draft), comm_id),
        )


def audit_decision(conn, comm_id: str, decision: str, editor_note: str = "") -> dict:
    if decision not in ("approved", "rejected"):
        raise ValueError("decision must be approved or rejected")
    row = conn.execute(
        "SELECT * FROM communications WHERE id=?", (comm_id,)
    ).fetchone()
    if not row:
        raise LookupError("communication not found")
    data = dict(row)
    if data.get("audit_status") != "pending":
        raise ValueError("only pending items can be audited")
    new_status = "approved" if decision == "approved" else "rejected"
    conn.execute(
        """
        UPDATE communications
        SET audit_status=?, audit_note=?, updated_at=datetime('now')
        WHERE id=?
        """,
        (new_status, (editor_note or "")[:500], comm_id),
    )
    updated = conn.execute(
        "SELECT * FROM communications WHERE id=?", (comm_id,)
    ).fetchone()
    return dict(updated)


def seed_audit_demo(conn) -> None:
    try:
        import communication_demo_data

        communication_demo_data.seed_all(conn)
    except Exception:
        pass
