"""AI工作助手 — Hermes Agent 后端（持久会话 + skill 路由）."""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
from typing import Any, Iterator, Optional

import hermes_client

logger = logging.getLogger("onboarding.assistant")

SECTION_META: dict[str, dict[str, str]] = {
    "goals": {"title": "目标", "subtitle": "季度 / 月度 / 短期"},
    "todos": {"title": "待办", "subtitle": "按目标分组"},
    "communication": {"title": "沟通", "subtitle": "飞书 / 邮件"},
    "intel": {"title": "资讯", "subtitle": "工作·行业 / 公司 / 生活"},
    "knowledge": {"title": "知识库", "subtitle": "长期沉淀与检索"},
    "output": {"title": "产出", "subtitle": "交付物"},
}

# 看板写/读操作 → 专用 skill（原生 /skill 注入，非全文拼 prompt）
_BOARD_SKILL_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"待办|todo|任务|加一条|新建.*待|删.*待|完成.*待|标记.*待", re.I), "onboarding-board-assistant"),
    (re.compile(r"目标|goal|季度|月度|短期目标", re.I), "onboarding-board-assistant"),
    (re.compile(r"沟通|邮件|飞书|未读|回复", re.I), "onboarding-board-assistant"),
    (re.compile(r"资讯|intel|新闻|周报", re.I), "onboarding-board-assistant"),
    (re.compile(r"知识库|kb|文档|搜索.*库", re.I), "onboarding-board-assistant"),
    (re.compile(r"同步|看板|帮我查|列出|有哪些", re.I), "onboarding-board-assistant"),
]

_SLASH_SKILL_RE = re.compile(r"^/(onboarding-[a-z0-9-]+)(?:\s+(.*))?$", re.I)

# 侧栏可显式 /slash 调用的 skill（与 skills/ 目录对齐）
CHAT_SLASH_SKILLS: tuple[tuple[str, str], ...] = (
    ("onboarding-board-assistant", "看板查改：待办、目标、沟通等"),
    ("onboarding-intel-sync", "资讯同步与策展"),
    ("onboarding-intel-summarize", "资讯条目中文摘要"),
    ("onboarding-kb-summarize", "知识库简介与标签"),
)

_SKILL_DEFAULT_INSTRUCTION: dict[str, str] = {
    "onboarding-intel-sync": "执行资讯同步与策展任务，完成后简要汇报结果。",
    "onboarding-intel-summarize": "对当前资讯库中待摘要条目执行中文摘要。",
    "onboarding-kb-summarize": "对知识库中待处理条目生成简介与标签。",
}

_PASSTHROUGH_SSE_EVENTS = frozenset({
    "thinking",
    "reasoning",
    "tool",
    "tool_complete",
    "warning",
    "clarify",
})


def ensure_assistant_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS assistant_state (
            id TEXT PRIMARY KEY DEFAULT 'default',
            hermes_session_id TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS assistant_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL,
            text TEXT NOT NULL,
            skill TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    conn.commit()


def _append_message(
    conn: sqlite3.Connection,
    role: str,
    text: str,
    *,
    skill: Optional[str] = None,
) -> None:
    body = (text or "").strip()
    if not body:
        return
    ensure_assistant_table(conn)
    conn.execute(
        "INSERT INTO assistant_messages (role, text, skill) VALUES (?, ?, ?)",
        (role, body[:16000], skill),
    )
    conn.commit()


def load_chat_history(conn: sqlite3.Connection, *, limit: int = 100) -> list[dict[str, str]]:
    ensure_assistant_table(conn)
    rows = conn.execute(
        """
        SELECT role, text, skill FROM assistant_messages
        ORDER BY id DESC LIMIT ?
        """,
        (max(1, min(limit, 200)),),
    ).fetchall()
    out: list[dict[str, str]] = []
    for role, text, skill in reversed(rows):
        item: dict[str, str] = {"role": str(role), "text": str(text)}
        if skill:
            item["skill"] = str(skill)
        out.append(item)
    return out


def clear_chat_history(conn: sqlite3.Connection) -> None:
    ensure_assistant_table(conn)
    conn.execute("DELETE FROM assistant_messages")
    conn.commit()


def _get_hermes_session(conn: sqlite3.Connection) -> Optional[str]:
    ensure_assistant_table(conn)
    row = conn.execute(
        "SELECT hermes_session_id FROM assistant_state WHERE id='default'"
    ).fetchone()
    sid = (row[0] if row else "") or ""
    if sid and hermes_client.session_alive(sid):
        return sid
    if sid:
        logger.info("assistant Hermes session stale, recreating: %s", sid)
    sid = hermes_client.new_session(title="onboarding-assistant")
    if not sid:
        return None
    conn.execute(
        """
        INSERT INTO assistant_state (id, hermes_session_id, updated_at)
        VALUES ('default', ?, datetime('now'))
        ON CONFLICT(id) DO UPDATE SET
            hermes_session_id=excluded.hermes_session_id,
            updated_at=datetime('now')
        """,
        (sid,),
    )
    conn.commit()
    return sid


def reset_assistant_session(conn: sqlite3.Connection) -> Optional[str]:
    ensure_assistant_table(conn)
    row = conn.execute(
        "SELECT hermes_session_id FROM assistant_state WHERE id='default'"
    ).fetchone()
    if row and row[0]:
        hermes_client.delete_session(str(row[0]))
    clear_chat_history(conn)
    sid = hermes_client.new_session(title="onboarding-assistant")
    if not sid:
        return None
    conn.execute(
        """
        INSERT INTO assistant_state (id, hermes_session_id, updated_at)
        VALUES ('default', ?, datetime('now'))
        ON CONFLICT(id) DO UPDATE SET
            hermes_session_id=excluded.hermes_session_id,
            updated_at=datetime('now')
        """,
        (sid,),
    )
    conn.commit()
    return sid


def _board_api_hint() -> str:
    base = os.environ.get("ONBOARDING_API_URL", "http://127.0.0.1:8000").rstrip("/")
    return f"ONBOARDING_API_URL={base}"


def _pick_skill(user_message: str, section: str) -> Optional[str]:
    text = f"{user_message} {section}"
    for pattern, skill in _BOARD_SKILL_RULES:
        if pattern.search(text):
            return skill
    return None


def _parse_slash_command(msg: str) -> tuple[Optional[str], str]:
    """Return (skill_slug, user_tail) when input is /onboarding-* …"""
    stripped = (msg or "").strip()
    m = _SLASH_SKILL_RE.match(stripped)
    if not m:
        return None, stripped
    slug = hermes_client.skill_slug(m.group(1))
    rest = (m.group(2) or "").strip()
    if hermes_client.resolve_skill_path(slug):
        return slug, rest
    return None, stripped


def list_assistant_skills() -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for slug, hint in CHAT_SLASH_SKILLS:
        if not hermes_client.resolve_skill_path(slug):
            continue
        out.append({"slug": slug, "command": f"/{slug}", "hint": hint})
    return out


def _build_skill_instruction(
    skill: str,
    user_tail: str,
    *,
    section: str,
    conn: Optional[sqlite3.Connection],
) -> str:
    if skill == "onboarding-board-assistant":
        snapshot = load_board_snapshot(conn) if conn else None
        return _build_board_instruction(
            user_tail or "请根据 skill 说明执行用户请求的看板操作",
            section=section,
            board_snapshot=snapshot,
        )
    meta = SECTION_META.get(section) or {"title": section, "subtitle": ""}
    default = _SKILL_DEFAULT_INSTRUCTION.get(skill, "请执行本 skill 的任务。")
    body = user_tail or default
    return (
        f"当前看板模块：{meta.get('title')}（{meta.get('subtitle')}）\n"
        f"{_board_api_hint()}\n\n{body}"
    )


def _build_board_instruction(
    user_message: str,
    *,
    section: str,
    board_snapshot: Optional[dict[str, Any]] = None,
) -> str:
    meta = SECTION_META.get(section) or {"title": section, "subtitle": ""}
    parts = [
        f"当前看板模块：{meta.get('title')}（{meta.get('subtitle')}）",
        _board_api_hint(),
        "",
        f"用户消息：{user_message.strip()}",
    ]
    if board_snapshot:
        parts.extend(["", "看板快照（只读）：", json.dumps(board_snapshot, ensure_ascii=False)[:4000]])
    return "\n".join(parts)


def _build_chat_message(
    user_message: str,
    *,
    section: str,
) -> str:
    """一般对话 — 不加载 skill，仅轻量上下文."""
    meta = SECTION_META.get(section) or {"title": section, "subtitle": ""}
    return (
        f"[看板助手 · 一般对话]\n"
        f"用户正在浏览「{meta.get('title')}」模块。\n"
        f"请用简洁中文回答；若涉及看板数据操作，提示用户说明要查/改什么。\n\n"
        f"{user_message.strip()}"
    )


def load_board_snapshot(conn: sqlite3.Connection) -> dict[str, Any]:
    goals = [
        dict(r)
        for r in conn.execute(
            "SELECT id,title,level,status FROM goals ORDER BY updated_at DESC LIMIT 12"
        ).fetchall()
    ]
    todos = [
        dict(r)
        for r in conn.execute(
            """
            SELECT id,title,stage,priority,goal_id,ddl
            FROM todos WHERE stage NOT IN ('done','abandoned')
            ORDER BY updated_at DESC LIMIT 20
            """
        ).fetchall()
    ]
    return {"goals": goals, "open_todos": todos}


def compose_turn(
    user_message: str,
    *,
    section: str = "goals",
    conn: Optional[sqlite3.Connection] = None,
) -> tuple[str, Optional[str], str]:
    """
    Returns (hermes_message, skill_name|None, display_command).
    skill_name set → native skill invocation; else plain chat.
    """
    msg = (user_message or "").strip()
    if not msg:
        return "", None, ""

    slash_skill, slash_rest = _parse_slash_command(msg)
    if slash_skill:
        instruction = _build_skill_instruction(
            slash_skill, slash_rest, section=section, conn=conn
        )
        expanded = hermes_client.build_skill_invocation_message(slash_skill, instruction)
        if expanded:
            display_tail = slash_rest or _SKILL_DEFAULT_INSTRUCTION.get(slash_skill, "")[:80]
            display = hermes_client.format_skill_command(slash_skill, display_tail)
            return expanded, slash_skill, display

    skill = _pick_skill(msg, section)
    snapshot = load_board_snapshot(conn) if conn else None
    if skill:
        instruction = _build_board_instruction(msg, section=section, board_snapshot=snapshot)
        expanded = hermes_client.build_skill_invocation_message(skill, instruction)
        if expanded:
            display = hermes_client.format_skill_command(skill, msg[:120])
            return expanded, skill, display
    chat_msg = _build_chat_message(msg, section=section)
    return chat_msg, None, msg


def get_embed_frame_url(conn: sqlite3.Connection) -> dict[str, Any]:
    """Return signed Hermes WebUI iframe URL bound to the assistant session."""
    if os.environ.get("HERMES_ASSISTANT_DISABLED", "").strip().lower() in ("1", "true", "yes"):
        return {"error": "AI工作助手已禁用（HERMES_ASSISTANT_DISABLED）"}
    if not os.environ.get("HERMES_PASSWORD", "").strip() and not hermes_client.HERMES_PASSWORD:
        return {"error": "未配置 HERMES_PASSWORD，无法连接 Hermes Agent"}
    sid = _get_hermes_session(conn)
    if not sid:
        return {"error": "无法创建 Hermes 会话"}
    url = hermes_client.build_embed_url(sid)
    if not url:
        return {"error": "无法生成嵌入链接（请配置 HERMES_EMBED_KEY 或 HERMES_PASSWORD）"}
    return {
        "url": url,
        "session_id": sid,
        "hermes_base": hermes_client.HERMES_BASE_URL,
    }


def stream_assistant_reply(
    conn: sqlite3.Connection,
    user_message: str,
    *,
    section: str = "goals",
) -> Iterator[dict[str, Any]]:
    if os.environ.get("HERMES_ASSISTANT_DISABLED", "").strip().lower() in ("1", "true", "yes"):
        yield {"event": "error", "data": {"message": "AI工作助手已禁用（HERMES_ASSISTANT_DISABLED）"}}
        return
    if not os.environ.get("HERMES_PASSWORD", "").strip() and not hermes_client.HERMES_PASSWORD:
        yield {
            "event": "error",
            "data": {"message": "未配置 HERMES_PASSWORD，无法连接 Hermes Agent"},
        }
        return

    hermes_msg, skill, display = compose_turn(user_message, section=section, conn=conn)
    if not hermes_msg:
        yield {"event": "error", "data": {"message": "消息为空"}}
        return

    sid = _get_hermes_session(conn)
    if not sid:
        yield {"event": "error", "data": {"message": "无法创建 Hermes 会话"}}
        return

    yield {"event": "meta", "data": {"skill": skill, "display": display, "session_id": sid}}

    _append_message(conn, "user", user_message.strip(), skill=skill)

    accumulated = ""
    try:
        for frame in hermes_client.stream_chat_events(hermes_msg, session_id=sid):
            ev = frame.get("event") or ""
            data = frame.get("data") or {}
            if ev == "approval":
                yield {
                    "event": "approval",
                    "data": {
                        "session_id": sid,
                        "intent_summary": data.get("intent_summary") or data.get("description") or "",
                        "description": data.get("description") or "",
                        "command": data.get("command") or "",
                        "approval_id": data.get("approval_id") or "",
                        "risk": data.get("risk") or "",
                    },
                }
                continue
            if ev in _PASSTHROUGH_SSE_EVENTS:
                yield {"event": ev, "data": data}
                continue
            if ev == "token" or (ev == "message" and data.get("text")):
                chunk = str(data.get("text") or "")
                accumulated += chunk
                yield {"event": "token", "data": {"text": chunk}}
            elif ev in ("done", "complete"):
                blocked = hermes_client.maybe_notify_hermes_blocked(
                    accumulated, "AI工作助手"
                )
                if blocked:
                    yield {
                        "event": "error",
                        "data": {
                            "message": f"Hermes 审批被拒绝或超时：{blocked}",
                            "kind": "approval_denied",
                        },
                    }
                else:
                    if accumulated.strip():
                        _append_message(conn, "assistant", accumulated.strip(), skill=skill)
                    yield {"event": "done", "data": {}}
                return
            elif ev == "error":
                yield {"event": "error", "data": data}
                return
        blocked = hermes_client.maybe_notify_hermes_blocked(accumulated, "AI工作助手")
        if blocked:
            yield {
                "event": "error",
                "data": {
                    "message": f"Hermes 审批被拒绝或超时：{blocked}",
                    "kind": "approval_denied",
                },
            }
        else:
            if accumulated.strip():
                _append_message(conn, "assistant", accumulated.strip(), skill=skill)
            yield {"event": "done", "data": {}}
    except Exception as e:
        logger.warning("assistant stream failed: %s", e)
        yield {"event": "error", "data": {"message": str(e)}}
