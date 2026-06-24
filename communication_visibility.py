"""Board visibility rules for communications (group filter, mute, agent/rules)."""
import json
import logging
import os
import re
from typing import Optional

logger = logging.getLogger("onboarding.communication.visibility")

USER_OPEN_ID = (
    os.environ.get("FEISHU_USER_OPEN_ID", "").strip()
    or os.environ.get("FEISHU_TARGET_OPEN_ID", "").strip()
)
MENTION_ALL_RE = re.compile(r"@所有人|@全体成员|@all\b|@All\b", re.I)
CARD_TAG_RE = re.compile(r'"tag"\s*:\s*"(text|plain_text|lark_md|markdown)"', re.I)


def get_user_open_id() -> str:
    return USER_OPEN_ID


def ensure_chat_settings_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS communication_chat_settings (
            chat_id TEXT PRIMARY KEY,
            chat_name TEXT DEFAULT '',
            muted INTEGER NOT NULL DEFAULT 0,
            feishu_muted INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )
    cols = {r[1] for r in conn.execute("PRAGMA table_info(communication_chat_settings)")}
    if "feishu_muted" not in cols:
        conn.execute(
            "ALTER TABLE communication_chat_settings ADD COLUMN feishu_muted INTEGER NOT NULL DEFAULT 0"
        )


def migrate_visibility_columns(conn) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(communications)")}
    additions = [
        ("board_visible", "INTEGER NOT NULL DEFAULT 1"),
        ("hidden_reason", "TEXT DEFAULT ''"),
        ("msg_type", "TEXT DEFAULT ''"),
        ("mentions_me", "INTEGER NOT NULL DEFAULT 0"),
        ("mentions_all", "INTEGER NOT NULL DEFAULT 0"),
        ("quotes_me", "INTEGER NOT NULL DEFAULT 0"),
    ]
    for name, ddl in additions:
        if name not in cols:
            conn.execute(f"ALTER TABLE communications ADD COLUMN {name} {ddl}")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_comm_board_visible ON communications(board_visible)"
    )
    ensure_chat_settings_table(conn)


def is_chat_muted(conn, chat_id: str) -> bool:
    """True if user muted this chat in看板 or飞书免打扰已同步."""
    if not chat_id:
        return False
    row = conn.execute(
        "SELECT muted, feishu_muted FROM communication_chat_settings WHERE chat_id=?",
        (chat_id,),
    ).fetchone()
    if not row:
        return False
    return bool(row[0]) or bool(row[1] if len(row) > 1 else 0)


def set_chat_muted(conn, chat_id: str, chat_name: str, muted: bool) -> None:
    ensure_chat_settings_table(conn)
    conn.execute(
        """
        INSERT INTO communication_chat_settings(chat_id, chat_name, muted, updated_at)
        VALUES (?,?,?,datetime('now'))
        ON CONFLICT(chat_id) DO UPDATE SET
            chat_name=excluded.chat_name,
            muted=excluded.muted,
            updated_at=datetime('now')
        """,
        (chat_id, chat_name or "", 1 if muted else 0),
    )


def set_feishu_chat_muted(conn, chat_id: str, chat_name: str, muted: bool) -> None:
    """Sync Feishu app 免打扰 into chat settings (does not override manual mute flag)."""
    ensure_chat_settings_table(conn)
    conn.execute(
        """
        INSERT INTO communication_chat_settings(chat_id, chat_name, feishu_muted, updated_at)
        VALUES (?,?,?,datetime('now'))
        ON CONFLICT(chat_id) DO UPDATE SET
            chat_name=CASE WHEN excluded.chat_name!='' THEN excluded.chat_name ELSE chat_name END,
            feishu_muted=excluded.feishu_muted,
            updated_at=datetime('now')
        """,
        (chat_id, chat_name or "", 1 if muted else 0),
    )


def _parse_json_content(content) -> Optional[dict]:
    if isinstance(content, dict):
        return content
    if isinstance(content, str) and content.strip().startswith("{"):
        try:
            parsed = json.loads(content)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _collect_text_nodes(obj, out: list, depth: int = 0) -> None:
    if depth > 8:
        return
    if isinstance(obj, str):
        s = obj.strip()
        if s and not s.startswith("{") and len(s) < 500:
            out.append(s)
        return
    if isinstance(obj, list):
        for item in obj:
            _collect_text_nodes(item, out, depth + 1)
        return
    if not isinstance(obj, dict):
        return
    tag = (obj.get("tag") or "").lower()
    if tag in ("text", "plain_text", "lark_md", "markdown"):
        t = (obj.get("text") or obj.get("content") or "").strip()
        if t:
            out.append(re.sub(r"<[^>]+>", "", t))
    for key in ("title", "text", "content", "summary", "subtitle", "header"):
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            out.append(val.strip())
    for key in ("elements", "body", "card", "header", "i18n_elements"):
        if key in obj:
            _collect_text_nodes(obj[key], out, depth + 1)


def extract_display_text(msg: dict) -> tuple[str, str]:
    """Human-readable summary + Feishu msg_type."""
    msg_type = (msg.get("msg_type") or "text").strip() or "text"
    body = msg.get("body") or {}
    content = body.get("content") or ""
    parsed = _parse_json_content(content)

    parts: list[str] = []
    if parsed:
        if msg_type == "text":
            t = (parsed.get("text") or "").strip()
            if t:
                parts.append(t)
        elif msg_type == "post":
            _collect_text_nodes(parsed.get("content") or parsed, parts)
        else:
            for key in ("title", "summary", "header"):
                if isinstance(parsed.get(key), str) and parsed[key].strip():
                    parts.append(parsed[key].strip())
            _collect_text_nodes(parsed.get("elements") or parsed, parts)
    elif isinstance(content, str) and content.strip():
        if content.strip().startswith("{"):
            p2 = _parse_json_content(content)
            if p2:
                _collect_text_nodes(p2, parts)
            else:
                parts.append(content.strip()[:200])
        else:
            parts.append(content.strip())

    seen = set()
    deduped = []
    for p in parts:
        p = re.sub(r"\s+", " ", p).strip()
        if p and p not in seen:
            seen.add(p)
            deduped.append(p)

    if deduped:
        text = " · ".join(deduped[:4])
        if msg_type == "interactive" and len(deduped) == 1:
            text = f"📋 {text}"
        return text[:2000], msg_type

    fallbacks = {
        "image": "[图片]",
        "file": "[文件]",
        "audio": "[语音]",
        "media": "[视频]",
        "sticker": "[表情]",
        "interactive": "[卡片消息]",
        "share_chat": "[分享会话]",
        "share_user": "[分享联系人]",
        "system": "[系统消息]",
    }
    return fallbacks.get(msg_type, f"[{msg_type}消息]"), msg_type


def parse_interaction_flags(msg: dict, conn, user_open_id: str) -> dict:
    """Detect @me, @all, reply-to-me."""
    mentions_me = 0
    mentions_all = 0
    quotes_me = 0
    blob = ""

    body = msg.get("body") or {}
    content = body.get("content") or ""
    if isinstance(content, str):
        blob = content
    elif isinstance(content, dict):
        blob = json.dumps(content, ensure_ascii=False)

    if MENTION_ALL_RE.search(blob):
        mentions_all = 1

    for m in msg.get("mentions") or []:
        if not isinstance(m, dict):
            continue
        mid = (m.get("id") or "").strip()
        key = (m.get("key") or "").lower()
        name = (m.get("name") or "").lower()
        if user_open_id and mid == user_open_id:
            mentions_me = 1
        if "all" in key or name in ("所有人", "全体成员", "all", "@所有人", "@全体成员"):
            mentions_all = 1

    parent_id = (msg.get("parent_id") or "").strip()
    root_id = (msg.get("root_id") or "").strip()
    if user_open_id:
        for ref_id in (parent_id, root_id):
            if not ref_id:
                continue
            row = conn.execute(
                "SELECT sender_id FROM communications WHERE external_message_id=?",
                (ref_id,),
            ).fetchone()
            if row and (row[0] or "").strip() == user_open_id:
                quotes_me = 1
                break
        if not quotes_me and parent_id:
            # Parent may not be synced yet — parse reply block in content
            parent = msg.get("parent") or {}
            if isinstance(parent, dict):
                ps = (parent.get("sender") or {}).get("id") or ""
                if ps.strip() == user_open_id:
                    quotes_me = 1

    return {
        "mentions_me": mentions_me,
        "mentions_all": mentions_all,
        "quotes_me": quotes_me,
    }


def evaluate_board_visible(
    *,
    chat_mode: str,
    chat_muted: bool,
    mentions_me: bool,
    mentions_all: bool,
    quotes_me: bool,
    purpose: str,
    todo_id: Optional[str],
    goal_id: Optional[str],
    link_confidence: str,
    user_dismissed: bool = False,
) -> tuple[int, str]:
    """Return (board_visible 0|1, hidden_reason).

    群消息规则：
    - 点对点：全部进看板
    - 免打扰群：仅 @我 / @全体 / 引用我的消息
    - 普通群：上述三者，或大模型判定与目标/待办 **强相关**（high 置信关联）
    """
    if user_dismissed:
        return 0, "user_dismiss"

    if chat_mode == "p2p":
        return 1, ""

    if mentions_me or mentions_all or quotes_me:
        return 1, ""

    if chat_muted:
        return 0, "group_muted"

    if (todo_id or goal_id) and link_confidence == "high":
        return 1, ""

    return 0, "auto_irrelevant"


def classify_for_visibility(
    conn,
    *,
    chat_mode: str,
    chat_name: str,
    sender_name: str,
    text: str,
    sender_type: str,
    has_trigger: bool = False,
    chat_muted: bool = False,
):
    import communication_classifier

    todos = [
        dict(r)
        for r in conn.execute(
            "SELECT id, title, stage, goal_id, ddl FROM todos ORDER BY updated_at DESC LIMIT 80"
        ).fetchall()
    ]
    goals = [
        dict(r)
        for r in conn.execute(
            "SELECT id, title, level, status FROM goals WHERE status='active' ORDER BY updated_at DESC LIMIT 80"
        ).fetchall()
    ]

    purpose_bits = communication_classifier.classify_via_rules(
        chat_mode=chat_mode,
        chat_name=chat_name,
        sender_name=sender_name,
        text=text,
        sender_type=sender_type,
    )
    link_bits = communication_classifier.classify_round_via_rules(
        current_round=[{"sender": sender_name, "text": text[:500]}],
        previous_round=[],
        candidate_todos=todos,
        candidate_goals=goals,
        chat_mode=chat_mode,
    )
    merged = {
        **link_bits,
        "purpose": purpose_bits.get("purpose") or link_bits.get("purpose"),
        "is_high_priority": purpose_bits.get("is_high_priority", False),
        "classifier": "rules",
    }

    need_hermes = (
        chat_mode != "p2p"
        and not chat_muted
        and not has_trigger
        and merged.get("link_confidence") != "high"
    )
    if not need_hermes:
        return merged

    hermes = communication_classifier.classify_via_hermes(
        channel="feishu",
        chat_mode=chat_mode,
        chat_name=chat_name,
        sender_name=sender_name,
        text=text,
    )
    if not hermes:
        return merged
    if not hermes.get("todo_id") and not hermes.get("goal_id"):
        if link_bits.get("todo_id") or link_bits.get("goal_id"):
            hermes["todo_id"] = link_bits.get("todo_id")
            hermes["goal_id"] = link_bits.get("goal_id")
            hermes["link_confidence"] = link_bits.get("link_confidence") or hermes.get(
                "link_confidence"
            )
    hermes.setdefault("is_high_priority", merged.get("is_high_priority", False))
    return hermes


def apply_visibility_on_insert(
    conn,
    *,
    chat_id: str,
    chat_name: str,
    chat_mode: str,
    sender_name: str,
    sender_type: str,
    text: str,
    flags: dict,
) -> dict:
    chat_muted = is_chat_muted(conn, chat_id)
    has_trigger = bool(
        flags.get("mentions_me") or flags.get("mentions_all") or flags.get("quotes_me")
    )
    if chat_mode != "p2p" and chat_muted and not has_trigger:
        return {
            "purpose": "unclassified",
            "is_high_priority": False,
            "todo_id": None,
            "goal_id": None,
            "link_confidence": "none",
            "link_reason": "",
            "reason": "group_muted",
            "board_visible": 0,
            "hidden_reason": "group_muted",
        }

    clf = classify_for_visibility(
        conn,
        chat_mode=chat_mode,
        chat_name=chat_name,
        sender_name=sender_name,
        text=text,
        sender_type=sender_type,
        has_trigger=has_trigger,
        chat_muted=chat_muted,
    )
    visible, reason = evaluate_board_visible(
        chat_mode=chat_mode,
        chat_muted=chat_muted,
        mentions_me=bool(flags.get("mentions_me")),
        mentions_all=bool(flags.get("mentions_all")),
        quotes_me=bool(flags.get("quotes_me")),
        purpose=clf.get("purpose") or "unclassified",
        todo_id=clf.get("todo_id"),
        goal_id=clf.get("goal_id"),
        link_confidence=clf.get("link_confidence") or "none",
    )
    return {
        **clf,
        "board_visible": visible,
        "hidden_reason": reason,
    }


def recompute_all_visibility(conn, *, respect_user_dismiss: bool = True) -> dict:
    """Re-run visibility for existing rows (e.g. after rule change or mute toggle)."""
    migrate_visibility_columns(conn)
    user_oid = get_user_open_id()
    rows = conn.execute(
        "SELECT * FROM communications WHERE channel='feishu'"
    ).fetchall()
    stats = {"total": 0, "visible": 0, "hidden": 0}
    for row in rows:
        stats["total"] += 1
        r = dict(row)
        if respect_user_dismiss and r.get("hidden_reason") == "user_dismiss":
            if r.get("board_visible"):
                stats["visible"] += 1
            else:
                stats["hidden"] += 1
            continue
        chat_mode = r.get("chat_mode") or "group"
        chat_id = r.get("chat_id") or ""
        chat_muted = is_chat_muted(conn, chat_id)
        visible, reason = evaluate_board_visible(
            chat_mode=chat_mode,
            chat_muted=chat_muted,
            mentions_me=bool(r.get("mentions_me")),
            mentions_all=bool(r.get("mentions_all")),
            quotes_me=bool(r.get("quotes_me")),
            purpose=r.get("purpose") or "unclassified",
            todo_id=r.get("todo_id"),
            goal_id=r.get("goal_id"),
            link_confidence=r.get("link_confidence") or "none",
        )
        conn.execute(
            """
            UPDATE communications SET
                board_visible=?, hidden_reason=?,
                updated_at=datetime('now')
            WHERE id=?
            """,
            (visible, reason, r["id"]),
        )
        if visible:
            stats["visible"] += 1
        else:
            stats["hidden"] += 1
    conn.commit()
    return stats
