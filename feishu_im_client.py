"""Feishu IM (messages) sync for communication board."""
import json
import logging
import os
import re
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from typing import Optional

import feishu_client

logger = logging.getLogger("onboarding.feishu_im")

TZ_CST = timezone(timedelta(hours=8))
BOT_HINTS = re.compile(r"机器人|助手|bot|公众号|通知助手|系统消息", re.I)
_FEISHU_ID_RE = re.compile(r"^(cli_|ou_|oc_)[a-z0-9_]+$", re.I)
# Feishu chat_mode: group | topic (话题群) | p2p — topic 也是群聊
_GROUP_CHAT_MODES = frozenset({"group", "topic_group", "topic"})


def normalize_chat_mode(raw: str) -> str:
    """Map Feishu chat_mode / chat_type to board chat_mode: p2p | group."""
    mode = (raw or "").strip().lower()
    if mode in _GROUP_CHAT_MODES:
        return "group"
    if mode == "p2p":
        return "p2p"
    if mode in ("private", "public"):
        return "group"
    return "group"


def is_notify_account(chat_name: str, sender_name: str, sender_type: str = "user") -> bool:
    """Bot / 公众号 / 通知助手 — shown in 通知号 section, not 群聊."""
    if (sender_type or "").strip() == "app":
        return True
    blob = f"{chat_name or ''} {sender_name or ''}"
    return bool(BOT_HINTS.search(blob))


def is_feishu_id_like(value: str) -> bool:
    s = (value or "").strip()
    return bool(s and _FEISHU_ID_RE.match(s))


def resolve_app_sender_name(chat: dict, sender_id: str = "") -> str:
    """Derive bot/公众号 display name when API only returns cli_* app id."""
    chat = chat or {}
    desc = (chat.get("description") or "").strip()
    if desc:
        m = re.search(r"([^\s，。！!😄\u2600-\u27BF]+)是", desc)
        if m:
            candidate = m.group(1).strip()
            if candidate and not is_feishu_id_like(candidate):
                return candidate
    name = (chat.get("name") or chat.get("chat_name") or "").strip()
    if name and not is_feishu_id_like(name):
        if "'s " in name:
            suffix = name.split("'s ", 1)[-1].strip()
            if suffix:
                return suffix
        return name
    return "通知号"


def notify_account_display_name(
    chat_name: str, sender_name: str, sender_type: str = "user"
) -> str:
    chat = (chat_name or "").strip()
    sender = (sender_name or "").strip()
    if (sender_type or "").strip() == "app":
        if sender and not is_feishu_id_like(sender):
            return sender
        if chat and not is_feishu_id_like(chat):
            return resolve_app_sender_name({"name": chat}, "")
    if BOT_HINTS.search(chat):
        return chat
    if BOT_HINTS.search(sender) and not is_feishu_id_like(sender):
        return sender
    if chat and not is_feishu_id_like(chat):
        return chat
    if sender and not is_feishu_id_like(sender):
        return sender
    return "通知"


def _is_bot_chat(chat_name: str, sender_type: str, sender_name: str = "") -> bool:
    return is_notify_account(chat_name, sender_name, sender_type)


def _ms_to_iso(ms: Optional[str]) -> str:
    try:
        ts = int(ms) / 1000
        return datetime.fromtimestamp(ts, tz=TZ_CST).isoformat()
    except (TypeError, ValueError):
        return datetime.now(tz=TZ_CST).isoformat()


def _extract_text(body: dict) -> str:
    if not body:
        return ""
    content = body.get("content") or ""
    if isinstance(content, dict):
        return (content.get("text") or content.get("title") or "").strip()
    if isinstance(content, str):
        content = content.strip()
        if content.startswith("{"):
            try:
                parsed = json.loads(content)
                if isinstance(parsed, dict):
                    return (parsed.get("text") or parsed.get("title") or content).strip()
            except json.JSONDecodeError:
                pass
        return content
    return str(content).strip()


def derive_conv_type(
    chat_mode: str,
    is_high_priority: bool,
    chat_name: str,
    sender_type: str,
    sender_name: str = "",
) -> str:
    mode = normalize_chat_mode(chat_mode)
    if is_notify_account(chat_name, sender_name, sender_type) or mode != "p2p":
        return "group"
    if is_high_priority:
        return "high_priority_p2p"
    return "p2p"


class ChatNameResolver:
    """Resolve chat/sender display names via IM APIs (no contact scope needed)."""

    def __init__(self, token: str):
        self.token = token
        self._members: dict[str, dict[str, str]] = {}
        self._chats: dict[str, dict] = {}

    def chat_info(self, chat_id: str) -> dict:
        if not chat_id:
            return {}
        if chat_id not in self._chats:
            try:
                payload = feishu_client.feishu_req(
                    "GET", f"/im/v1/chats/{chat_id}", token=self.token
                )
                self._chats[chat_id] = payload.get("data") or {}
            except Exception as e:
                logger.debug("chat info %s failed: %s", chat_id[:12], e)
                self._chats[chat_id] = {}
        return self._chats[chat_id]

    def member_names(self, chat_id: str) -> dict[str, str]:
        if not chat_id:
            return {}
        if chat_id not in self._members:
            mapping: dict[str, str] = {}
            page_token = None
            for _ in range(10):
                query: dict = {"page_size": 100, "member_id_type": "open_id"}
                if page_token:
                    query["page_token"] = page_token
                try:
                    payload = feishu_client.feishu_req(
                        "GET",
                        f"/im/v1/chats/{chat_id}/members",
                        token=self.token,
                        query=query,
                    )
                except Exception as e:
                    logger.debug("chat members %s failed: %s", chat_id[:12], e)
                    break
                data = payload.get("data") or {}
                for item in data.get("items") or []:
                    mid = (item.get("member_id") or "").strip()
                    mname = (item.get("name") or "").strip()
                    if mid and mname:
                        mapping[mid] = mname
                if not data.get("has_more"):
                    break
                page_token = data.get("page_token")
            self._members[chat_id] = mapping
        return self._members[chat_id]

    def resolve_chat_name(self, chat: dict, chat_id: str) -> str:
        chat = chat or {}
        name = (chat.get("name") or chat.get("chat_name") or "").strip()
        if name and not is_feishu_id_like(name):
            return name
        info = self.chat_info(chat_id)
        name = (info.get("name") or "").strip()
        if name and not is_feishu_id_like(name):
            return name
        return chat_id or "会话"

    def resolve_sender_name(self, sender: dict, chat: dict, chat_id: str) -> str:
        sender = sender or {}
        chat = chat or {}
        sender_id = (sender.get("id") or sender.get("sender_id") or "").strip()
        sender_type = (sender.get("sender_type") or "user").strip()
        sender_name = (sender.get("name") or "").strip()

        if sender_name and not is_feishu_id_like(sender_name):
            return sender_name

        if sender_type == "app" or sender_id.startswith("cli_"):
            merged = dict(chat)
            if chat_id:
                merged.update(self.chat_info(chat_id))
            return resolve_app_sender_name(merged, sender_id)

        if sender_id and chat_id:
            hit = self.member_names(chat_id).get(sender_id)
            if hit:
                return hit

        return sender_id if sender_id and not is_feishu_id_like(sender_id) else "未知"


def backfill_feishu_display_names(
    conn, token: str, resolver: Optional[ChatNameResolver] = None, *, only_broken: bool = True
) -> dict:
    """Refresh sender_name/chat_name for existing Feishu rows."""
    import sqlite3

    conn.row_factory = sqlite3.Row
    resolver = resolver or ChatNameResolver(token)
    rows = conn.execute(
        "SELECT * FROM communications WHERE channel='feishu'"
    ).fetchall()
    fixed = 0
    checked = 0
    for row in rows:
        r = dict(row)
        if only_broken:
            needs = any(
                is_feishu_id_like((r.get(k) or "").strip())
                for k in ("sender_name", "chat_name")
            )
            if not needs:
                continue
        checked += 1
        parsed = _parse_raw_feishu_fields(r.get("raw_json") or "", r)
        chat_id = (r.get("chat_id") or "").strip()
        chat = {}
        if r.get("raw_json"):
            try:
                chat = json.loads(r["raw_json"]).get("chat") or {}
            except json.JSONDecodeError:
                pass
        sender = {}
        if r.get("raw_json"):
            try:
                sender = json.loads(r["raw_json"]).get("msg", {}).get("sender") or {}
            except json.JSONDecodeError:
                pass

        chat_name = resolver.resolve_chat_name(chat, chat_id) or parsed["chat_name"]
        sender_name = resolver.resolve_sender_name(sender, chat, chat_id) or parsed["sender_name"]
        chat_mode = parsed["chat_mode"]
        sender_type = parsed["sender_type"]
        title = (r.get("title") or "").strip()
        body = (r.get("body") or "").strip()
        title, body, sender_name = _normalize_feishu_text(
            title,
            body,
            chat_mode=chat_mode,
            chat_name=chat_name,
            sender_name=sender_name,
            sender_type=sender_type,
        )
        is_high = bool(r.get("is_high_priority"))
        conv_type = derive_conv_type(
            chat_mode, is_high, chat_name, sender_type, sender_name
        )
        if (
            chat_name != (r.get("chat_name") or "")
            or sender_name != (r.get("sender_name") or "")
            or title != (r.get("title") or "")
            or body != (r.get("body") or "")
            or conv_type != (r.get("conv_type") or "")
        ):
            conn.execute(
                """
                UPDATE communications SET
                    chat_name=?, sender_name=?, title=?, body=?, conv_type=?,
                    updated_at=datetime('now')
                WHERE id=?
                """,
                (chat_name, sender_name, title, body, conv_type, r["id"]),
            )
            fixed += 1
    return {"checked": checked if only_broken else len(rows), "fixed": fixed}


def _parse_raw_feishu_fields(raw_json: str, row: dict) -> dict:
    """Extract chat/sender fields from stored raw_json."""
    out = {
        "chat_name": (row.get("chat_name") or "").strip(),
        "sender_name": (row.get("sender_name") or "").strip(),
        "sender_type": (row.get("sender_type") or "user").strip() or "user",
        "chat_mode": normalize_chat_mode(row.get("chat_mode") or "group"),
    }
    if not raw_json:
        return out
    try:
        data = json.loads(raw_json)
        chat = data.get("chat") or {}
        msg = data.get("msg") or {}
        sender = msg.get("sender") or {}
        if chat.get("name"):
            out["chat_name"] = str(chat["name"]).strip()
        if sender.get("name"):
            out["sender_name"] = str(sender["name"]).strip()
        out["sender_type"] = (sender.get("sender_type") or out["sender_type"] or "user").strip()
        raw_mode = chat.get("chat_mode") or chat.get("chat_type") or row.get("chat_mode")
        out["chat_mode"] = normalize_chat_mode(raw_mode)
    except json.JSONDecodeError:
        pass
    return out


def _normalize_feishu_text(
    title: str,
    body: str,
    *,
    chat_mode: str,
    chat_name: str,
    sender_name: str,
    sender_type: str,
) -> tuple[str, str, str]:
    """Canonical title/body for card display; returns (title, body, sender_name)."""
    title = (title or "").strip()
    body = (body or "").strip()
    sender_name = (sender_name or "").strip()
    notify = is_notify_account(chat_name, sender_name, sender_type)
    if not body and title:
        body = title
    if chat_mode == "group" and not notify and sender_name:
        for sep in ("：", ":"):
            prefix = f"{sender_name}{sep}"
            if body.startswith(prefix):
                body = body[len(prefix) :].strip()
                break
    if not title and body:
        title = body[:120] + ("…" if len(body) > 120 else "")
    return title[:120], body[:2000], sender_name


def repair_communications_display(conn) -> dict:
    """Normalize conv_type, sender_type, and text fields for card display."""
    import sqlite3

    migrate_sender_type_column(conn)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM communications").fetchall()
    stats = {"checked": 0, "fixed": 0, "demo_fixed": 0}
    for row in rows:
        stats["checked"] += 1
        r = dict(row)
        channel = r.get("channel") or "feishu"
        parsed = _parse_raw_feishu_fields(r.get("raw_json") or "", r)
        chat_name = parsed["chat_name"]
        sender_name = parsed["sender_name"]
        sender_type = parsed["sender_type"]
        chat_mode = parsed["chat_mode"]
        title = (r.get("title") or "").strip()
        body = (r.get("body") or "").strip()

        if channel == "feishu":
            title, body, sender_name = _normalize_feishu_text(
                title,
                body,
                chat_mode=chat_mode,
                chat_name=chat_name,
                sender_name=sender_name,
                sender_type=sender_type,
            )
            is_high = bool(r.get("is_high_priority"))
            conv_type = derive_conv_type(
                chat_mode, is_high, chat_name, sender_type, sender_name
            )
        elif channel == "email":
            conv_type = r.get("conv_type") or "group"
            if not body and title:
                body = title
            if not title and body:
                title = body[:120]
        else:
            conv_type = r.get("conv_type") or "group"

        new_vals = {
            "chat_mode": chat_mode,
            "conv_type": conv_type,
            "chat_name": chat_name,
            "sender_name": sender_name,
            "sender_type": sender_type,
            "title": title,
            "body": body,
        }
        changed = any(str(r.get(k) or "") != str(v or "") for k, v in new_vals.items())
        if changed:
            conn.execute(
                """
                UPDATE communications SET
                    chat_mode=?, conv_type=?, chat_name=?, sender_name=?, sender_type=?,
                    title=?, body=?, updated_at=datetime('now')
                WHERE id=?
                """,
                (
                    new_vals["chat_mode"],
                    new_vals["conv_type"],
                    new_vals["chat_name"],
                    new_vals["sender_name"],
                    new_vals["sender_type"],
                    new_vals["title"],
                    new_vals["body"],
                    r["id"],
                ),
            )
            stats["fixed"] += 1

    stats["demo_fixed"] = 0
    return stats


def repair_communications_conv_type(conn) -> dict:
    """Backward-compatible alias; runs full display repair."""
    return repair_communications_display(conn)


def ensure_communications_table(conn) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS communications (
            id TEXT PRIMARY KEY,
            channel TEXT NOT NULL DEFAULT 'feishu',
            conv_type TEXT NOT NULL DEFAULT 'group'
                CHECK(conv_type IN ('high_priority_p2p','p2p','group')),
            purpose TEXT NOT NULL DEFAULT 'unclassified'
                CHECK(purpose IN ('notify','task','consult','unclassified','marketing')),
            read_status TEXT NOT NULL DEFAULT 'unread'
                CHECK(read_status IN ('read','unread')),
            reply_status TEXT NOT NULL DEFAULT 'unreplied'
                CHECK(reply_status IN ('replied','unreplied')),
            title TEXT NOT NULL,
            body TEXT DEFAULT '',
            sender_name TEXT DEFAULT '',
            sender_id TEXT DEFAULT '',
            chat_id TEXT DEFAULT '',
            chat_name TEXT DEFAULT '',
            external_message_id TEXT UNIQUE,
            is_high_priority INTEGER NOT NULL DEFAULT 0,
            chat_mode TEXT DEFAULT '',
            received_at TEXT NOT NULL,
            classified_at TEXT DEFAULT '',
            raw_json TEXT DEFAULT '',
            auto_reply_flag TEXT NOT NULL DEFAULT 'none',
            audit_status TEXT NOT NULL DEFAULT 'none',
            auto_reply_draft TEXT DEFAULT '',
            audit_note TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_comm_conv_type ON communications(conv_type);
        CREATE INDEX IF NOT EXISTS idx_comm_received ON communications(received_at);
        CREATE INDEX IF NOT EXISTS idx_comm_read ON communications(read_status);
        CREATE INDEX IF NOT EXISTS idx_comm_reply ON communications(reply_status);
        CREATE INDEX IF NOT EXISTS idx_comm_audit ON communications(audit_status);
        """
    )
    migrate_communications_auto_reply_columns(conn)


def migrate_communications_auto_reply_columns(conn) -> None:
    """Add auto-reply / audit / visibility columns to existing DBs."""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(communications)")}
    additions = [
        ("auto_reply_flag", "TEXT NOT NULL DEFAULT 'none'"),
        ("audit_status", "TEXT NOT NULL DEFAULT 'none'"),
        ("auto_reply_draft", "TEXT DEFAULT ''"),
        ("audit_note", "TEXT DEFAULT ''"),
        ("reply_body", "TEXT DEFAULT ''"),
        ("reply_is_auto", "INTEGER NOT NULL DEFAULT 0"),
        ("sender_type", "TEXT NOT NULL DEFAULT 'user'"),
    ]
    for name, ddl in additions:
        if name not in cols:
            conn.execute(f"ALTER TABLE communications ADD COLUMN {name} {ddl}")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_comm_audit ON communications(audit_status)"
    )
    try:
        import communication_rounds

        communication_rounds.ensure_conversation_rounds_schema(conn)
    except Exception as e:
        logger.warning("conversation rounds schema skipped: %s", e)
    try:
        import communication_visibility

        communication_visibility.migrate_visibility_columns(conn)
    except Exception as e:
        logger.warning("visibility schema skipped: %s", e)


def migrate_sender_type_column(conn) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(communications)")}
    if "sender_type" not in cols:
        conn.execute(
            "ALTER TABLE communications ADD COLUMN sender_type TEXT NOT NULL DEFAULT 'user'"
        )


def list_chats(token: str, page_size: int = 50) -> list:
    chats = []
    page_token = None
    for _ in range(10):
        query = {"page_size": page_size}
        if page_token:
            query["page_token"] = page_token
        payload = feishu_client.feishu_req("GET", "/im/v1/chats", token=token, query=query)
        items = (payload.get("data") or {}).get("items") or []
        chats.extend(items)
        page_token = (payload.get("data") or {}).get("page_token")
        if not page_token or not items:
            break
    return chats


def fetch_chat_mute_status(token: str, chat_ids: list[str]) -> dict[str, bool]:
    """Feishu 免打扰：POST /im/v1/chat_user_setting/batch_get_mute_status"""
    out: dict[str, bool] = {}
    if not chat_ids:
        return out
    batch_size = 100
    for i in range(0, len(chat_ids), batch_size):
        chunk = [c for c in chat_ids[i : i + batch_size] if c]
        if not chunk:
            continue
        try:
            payload = feishu_client.feishu_req(
                "POST",
                "/im/v1/chat_user_setting/batch_get_mute_status",
                token=token,
                body={"chat_ids": chunk},
            )
            data = payload.get("data") or {}
            for item in data.get("mute_status_list") or data.get("items") or []:
                if not isinstance(item, dict):
                    continue
                cid = (item.get("chat_id") or "").strip()
                if cid:
                    out[cid] = bool(item.get("is_muted") or item.get("mute_status"))
        except Exception as e:
            logger.warning("batch_get_mute_status failed: %s", e)
    return out


def sync_feishu_mute_settings(conn, token: str, chats: list[dict]) -> dict[str, int]:
    """Pull Feishu DND into communication_chat_settings.feishu_muted."""
    import communication_visibility

    communication_visibility.ensure_chat_settings_table(conn)
    group_ids = [
        (c.get("chat_id") or "").strip()
        for c in chats
        if (c.get("chat_mode") or c.get("chat_type") or "") not in ("p2p", "peer", "private")
    ]
    group_ids = [x for x in group_ids if x]
    muted_map = fetch_chat_mute_status(token, group_ids)
    synced = 0
    for chat in chats:
        chat_id = (chat.get("chat_id") or "").strip()
        if not chat_id or chat_id not in muted_map:
            continue
        chat_name = (chat.get("name") or chat.get("chat_name") or "").strip()
        communication_visibility.set_feishu_chat_muted(
            conn, chat_id, chat_name, muted_map[chat_id]
        )
        synced += 1
    conn.commit()
    return {"synced": synced, "muted": sum(1 for v in muted_map.values() if v)}


def _unix_sec(dt: datetime) -> int:
    """Feishu IM list API expects second-level timestamps for start_time/end_time."""
    return int(dt.timestamp())


def list_messages(
    token: str,
    chat_id: str,
    start_time: Optional[int] = None,
    end_time: Optional[int] = None,
    page_size: int = 50,
) -> list:
    messages = []
    page_token = None
    for _ in range(5):
        query = {
            "container_id_type": "chat",
            "container_id": chat_id,
            "page_size": page_size,
            "sort_type": "ByCreateTimeDesc",
        }
        if start_time is not None:
            query["start_time"] = str(start_time)
        if end_time is not None:
            query["end_time"] = str(end_time)
        if page_token:
            query["page_token"] = page_token
        payload = feishu_client.feishu_req("GET", "/im/v1/messages", token=token, query=query)
        items = (payload.get("data") or {}).get("items") or []
        messages.extend(items)
        page_token = (payload.get("data") or {}).get("page_token")
        if not page_token or not items:
            break
    return messages


def upsert_message(
    conn, msg: dict, chat: dict, token: str, resolver: Optional[ChatNameResolver] = None
) -> str:
    """Insert new message; return 'created'|'skipped'|'error'."""
    import communication_visibility

    message_id = (msg.get("message_id") or msg.get("msg_id") or "").strip()
    if not message_id:
        return "skipped"

    existing = conn.execute(
        "SELECT id FROM communications WHERE external_message_id=?",
        (message_id,),
    ).fetchone()
    if existing:
        return "skipped"

    text, msg_type = communication_visibility.extract_display_text(msg)
    if not text:
        return "skipped"

    user_oid = communication_visibility.get_user_open_id()
    flags = communication_visibility.parse_interaction_flags(msg, conn, user_oid)

    sender = msg.get("sender") or {}
    sender_id = (sender.get("id") or sender.get("sender_id") or "").strip()
    sender_type = (sender.get("sender_type") or "user").strip()
    chat_id = (chat.get("chat_id") or msg.get("chat_id") or "").strip()
    if resolver is None:
        resolver = ChatNameResolver(token)
    chat_name = resolver.resolve_chat_name(chat, chat_id)
    sender_name = resolver.resolve_sender_name(sender, chat, chat_id)
    raw_mode = (chat.get("chat_mode") or chat.get("chat_type") or "group").strip()
    chat_mode_norm = normalize_chat_mode(raw_mode)

    vis = communication_visibility.apply_visibility_on_insert(
        conn,
        chat_id=chat_id,
        chat_name=chat_name,
        chat_mode=chat_mode_norm,
        sender_name=sender_name,
        sender_type=sender_type,
        text=text,
        flags=flags,
    )
    is_high = bool(vis.get("is_high_priority"))
    conv_type = derive_conv_type(
        chat_mode_norm, is_high, chat_name, sender_type, sender_name
    )
    received_at = _ms_to_iso(msg.get("create_time"))
    title = text[:120] + ("…" if len(text) > 120 else "")
    now = datetime.now().isoformat()
    cid = "c" + uuid.uuid4().hex[:10]

    conn.execute(
        """
        INSERT INTO communications(
            id, channel, conv_type, purpose, read_status, reply_status,
            title, body, sender_name, sender_id, chat_id, chat_name,
            external_message_id, is_high_priority, chat_mode, received_at,
            classified_at, raw_json, updated_at,
            board_visible, hidden_reason, msg_type,
            mentions_me, mentions_all, quotes_me,
            todo_id, goal_id, link_confidence, sender_type
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            cid,
            "feishu",
            conv_type,
            vis.get("purpose") or "unclassified",
            "unread",
            "unreplied",
            title,
            text[:2000],
            sender_name,
            sender_id,
            chat_id,
            chat_name,
            message_id,
            1 if is_high else 0,
            chat_mode_norm,
            received_at,
            now if vis.get("purpose") else "",
            json.dumps({"msg": msg, "chat": chat}, ensure_ascii=False)[:8000],
            now,
            vis.get("board_visible", 1),
            vis.get("hidden_reason") or "",
            msg_type,
            flags.get("mentions_me", 0),
            flags.get("mentions_all", 0),
            flags.get("quotes_me", 0),
            vis.get("todo_id"),
            vis.get("goal_id"),
            vis.get("link_confidence") or "none",
            sender_type,
        ),
    )
    try:
        import communication_rounds

        communication_rounds.on_communication_inserted(conn, comm_id=cid)
    except Exception as e:
        logger.warning("round hook skipped for %s: %s", cid, e)
    return "created"


def _fetch_chat_messages(
    token: str, chat: dict, start_sec: int, end_sec: int
) -> tuple[dict, list]:
    chat_id = chat.get("chat_id")
    if not chat_id:
        return chat, []
    messages = list_messages(token, chat_id, start_time=start_sec, end_time=end_sec)
    messages.sort(key=lambda m: int(m.get("create_time") or 0))
    return chat, messages


def fetch_message(token: str, message_id: str) -> dict:
    """GET single message by id (user token)."""
    mid = (message_id or "").strip()
    if not mid:
        return {}
    payload = feishu_client.feishu_req(
        "GET",
        f"/im/v1/messages/{mid}",
        token=token,
        query={"user_id_type": "open_id"},
    )
    return (payload.get("data") or {}).get("message") or payload.get("data") or {}


def _event_to_message(event: dict) -> tuple[dict, dict]:
    """Build (msg, chat_stub) dicts from im.message.receive_v1 event."""
    message = event.get("message") or {}
    sender = event.get("sender") or message.get("sender") or {}
    chat_id = (message.get("chat_id") or event.get("chat_id") or "").strip()
    chat_type = (message.get("chat_type") or event.get("chat_type") or "group").strip()
    chat_mode = "p2p" if chat_type in ("p2p", "private", "peer") else "group"
    content = message.get("content") or ""
    msg_type = (message.get("message_type") or message.get("msg_type") or "text").strip()
    msg = {
        "message_id": message.get("message_id") or message.get("msg_id") or "",
        "chat_id": chat_id,
        "create_time": message.get("create_time") or event.get("create_time") or "",
        "msg_type": msg_type or "text",
        "body": {"content": content},
        "sender": sender,
    }
    chat = {"chat_id": chat_id, "chat_mode": chat_mode, "chat_type": chat_type}
    return msg, chat


def ingest_im_event(conn, token: str, event: dict) -> dict:
    """Handle one im.message.receive_v1 payload — upsert + optional chat catch-up."""
    stats = {"event": "im.message.receive_v1", "created": 0, "skipped": 0, "chat_sync": {}}
    msg, chat = _event_to_message(event)
    chat_id = chat.get("chat_id") or ""
    message_id = (msg.get("message_id") or "").strip()

    resolver = ChatNameResolver(token)
    if message_id:
        full = fetch_message(token, message_id)
        if full:
            msg = full
            if not chat_id:
                chat_id = (full.get("chat_id") or "").strip()
                chat["chat_id"] = chat_id

    if message_id and msg:
        try:
            result = upsert_message(conn, msg, chat, token, resolver=resolver)
            if result == "created":
                stats["created"] += 1
            else:
                stats["skipped"] += 1
        except Exception as e:
            logger.warning("event upsert failed: %s", e)
            stats["error"] = str(e)

    if chat_id:
        catchup_min = int(os.environ.get("FEISHU_IM_EVENT_CATCHUP_MINUTES", "120"))
        stats["chat_sync"] = sync_feishu_im_chat(
            conn, token, chat_id, minutes=catchup_min, resolver=resolver
        )
    return stats


def sync_feishu_im_chat(
    conn,
    token: str,
    chat_id: str,
    *,
    minutes: int = 120,
    resolver: Optional[ChatNameResolver] = None,
) -> dict:
    """Incremental pull for a single chat (used after webhook / WS event)."""
    chat_id = (chat_id or "").strip()
    if not chat_id:
        return {"skipped": True}
    now = datetime.now(tz=TZ_CST)
    start_sec = _unix_sec(now - timedelta(minutes=minutes))
    end_sec = _unix_sec(now)
    resolver = resolver or ChatNameResolver(token)
    chat_info = resolver.chat_info(chat_id)
    chat = {
        "chat_id": chat_id,
        "name": chat_info.get("name") or "",
        "chat_mode": chat_info.get("chat_mode") or chat_info.get("chat_type") or "group",
    }
    stats = {"chat_id": chat_id, "messages_seen": 0, "created": 0, "skipped": 0}
    try:
        messages = list_messages(token, chat_id, start_time=start_sec, end_time=end_sec)
        messages.sort(key=lambda m: int(m.get("create_time") or 0))
    except Exception as e:
        logger.warning("chat sync %s failed: %s", chat_id[:12], e)
        stats["error"] = str(e)
        return stats
    for msg in messages:
        stats["messages_seen"] += 1
        try:
            result = upsert_message(conn, msg, chat, token, resolver=resolver)
            if result == "created":
                stats["created"] += 1
            else:
                stats["skipped"] += 1
        except Exception as e:
            logger.warning("chat upsert failed: %s", e)
    conn.commit()
    return stats


def sync_feishu_im_to_board(
    conn, token: str, days: Optional[int] = None, *, reconcile: bool = False
) -> dict:
    ensure_communications_table(conn)
    if days is None:
        if reconcile:
            days = int(os.environ.get("FEISHU_IM_RECONCILE_DAYS", "7"))
        else:
            days = int(os.environ.get("FEISHU_IM_SYNC_DAYS", "3"))
    stats = {
        "mode": "reconcile" if reconcile else "incremental",
        "chats": 0,
        "messages_seen": 0,
        "created": 0,
        "skipped": 0,
        "errors": 0,
    }
    now = datetime.now(tz=TZ_CST)
    start_sec = _unix_sec(now - timedelta(days=days))
    end_sec = _unix_sec(now)

    try:
        chats = list_chats(token)
    except Exception as e:
        logger.warning("list chats failed: %s", e)
        raise

    stats["chats"] = len(chats)
    resolver = ChatNameResolver(token)
    try:
        stats["feishu_mute"] = sync_feishu_mute_settings(conn, token, chats)
    except Exception as e:
        logger.warning("feishu mute sync skipped: %s", e)
        stats["feishu_mute"] = {"error": str(e)}

    workers = min(4, max(1, len(chats)))
    chat_messages: list[tuple[dict, list]] = []
    if chats:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(_fetch_chat_messages, token, chat, start_sec, end_sec)
                for chat in chats
                if chat.get("chat_id")
            ]
            for fut in as_completed(futures):
                try:
                    chat_messages.append(fut.result())
                except Exception as e:
                    logger.warning("parallel list messages failed: %s", e)
                    stats["errors"] += 1

    for chat, messages in chat_messages:
        chat_id = chat.get("chat_id")
        if not chat_id:
            continue
        for msg in messages:
            stats["messages_seen"] += 1
            try:
                result = upsert_message(conn, msg, chat, token, resolver=resolver)
                if result == "created":
                    stats["created"] += 1
                else:
                    stats["skipped"] += 1
            except Exception as e:
                logger.warning("upsert message failed: %s", e)
                stats["errors"] += 1
        try:
            conn.commit()
        except Exception:
            pass

    run_maintenance = reconcile or stats["created"] > 0 or os.environ.get(
        "FEISHU_IM_BACKFILL_ALWAYS", ""
    ).strip().lower() in ("1", "true", "yes")
    if run_maintenance:
        try:
            stats["name_backfill"] = backfill_feishu_display_names(
                conn, token, resolver=resolver, only_broken=True
            )
            stats["conv_type_repair"] = repair_communications_display(conn)
            import communication_visibility

            recompute = communication_visibility.recompute_all_visibility(conn)
            stats["visibility"] = recompute
        except Exception as e:
            logger.warning("visibility recompute skipped: %s", e)
    else:
        stats["name_backfill"] = {"skipped": True, "reason": "no new messages"}
        stats["visibility"] = {"skipped": True}
    conn.commit()
    import sync_state

    sync_state.touch_sync_state(
        conn, "feishu_im_last_reconcile" if reconcile else "feishu_im_last_pull"
    )
    return stats


def seed_demo_communications(conn) -> None:
    """Upsert structured demo rows (see communication_demo_data.py)."""
    try:
        import communication_demo_data

        communication_demo_data.seed_all(conn)
    except Exception as e:
        logger.warning("demo seed skipped: %s", e)
