"""资讯 (intel) — aggregated news/information items."""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import uuid
from datetime import datetime
from typing import Any, Optional

logger = logging.getLogger("onboarding.intel")

INTEL_TIERS = ("work", "company", "life")
INTEL_TIER_LABELS = {
    "work": "工作 · 行业",
    "company": "公司",
    "life": "生活",
}
INTEL_SOURCE_TYPES = (
    "oa",
    "official_site",
    "wechat_mp",
    "rss",
    "web_search",
    "comm_promote",
    "manual",
    "bilibili",
)


def ensure_intel_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS intel_items (
            id TEXT PRIMARY KEY,
            tier TEXT NOT NULL CHECK(tier IN ('work','company','life')),
            title TEXT NOT NULL,
            summary TEXT DEFAULT '',
            body TEXT DEFAULT '',
            source_url TEXT DEFAULT '',
            source_name TEXT DEFAULT '',
            source_type TEXT NOT NULL DEFAULT 'manual',
            read_status TEXT NOT NULL DEFAULT 'unread'
                CHECK(read_status IN ('read','unread')),
            is_focus INTEGER NOT NULL DEFAULT 0,
            todo_id TEXT DEFAULT '',
            goal_id TEXT DEFAULT '',
            link_confidence TEXT DEFAULT 'none',
            communication_id TEXT DEFAULT '',
            external_id TEXT DEFAULT '',
            published_at TEXT DEFAULT '',
            fetched_at TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_intel_tier ON intel_items(tier);
        CREATE INDEX IF NOT EXISTS idx_intel_read ON intel_items(read_status);
        CREATE INDEX IF NOT EXISTS idx_intel_external ON intel_items(external_id);
        CREATE INDEX IF NOT EXISTS idx_intel_comm ON intel_items(communication_id);
        CREATE TABLE IF NOT EXISTS intel_seen_external (
            external_id TEXT PRIMARY KEY,
            first_listed_at TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS intel_sources (
            id TEXT PRIMARY KEY,
            tier TEXT NOT NULL CHECK(tier IN ('work','company','life')),
            source_type TEXT NOT NULL,
            name TEXT NOT NULL,
            config_json TEXT DEFAULT '{}',
            enabled INTEGER NOT NULL DEFAULT 1,
            cron_schedule TEXT DEFAULT 'daily',
            last_sync_at TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """
    )
    _migrate_intel_columns(conn)
    conn.commit()


def _migrate_intel_columns(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(intel_items)")}
    backfill = False
    if "listed_at" not in cols:
        conn.execute("ALTER TABLE intel_items ADD COLUMN listed_at TEXT DEFAULT ''")
        backfill = True
    if "read_at" not in cols:
        conn.execute("ALTER TABLE intel_items ADD COLUMN read_at TEXT DEFAULT ''")
        backfill = True
    if not backfill:
        return
    conn.execute(
        """
        UPDATE intel_items
        SET listed_at = COALESCE(NULLIF(listed_at,''), NULLIF(fetched_at,''), created_at)
        WHERE listed_at IS NULL OR listed_at = ''
        """
    )
    conn.execute(
        """
        UPDATE intel_items
        SET read_at = COALESCE(NULLIF(read_at,''), updated_at, created_at)
        WHERE read_status = 'read' AND (read_at IS NULL OR read_at = '')
        """
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO intel_seen_external(external_id, first_listed_at)
        SELECT external_id,
               COALESCE(NULLIF(listed_at,''), NULLIF(fetched_at,''), created_at)
        FROM intel_items
        WHERE external_id != ''
        """
    )


def known_intel_external_ids(conn: sqlite3.Connection) -> set[str]:
    """external_id ever listed in intel (incl. purged / promoted)."""
    ensure_intel_tables(conn)
    rows = conn.execute(
        """
        SELECT external_id FROM intel_seen_external
        UNION
        SELECT external_id FROM intel_items WHERE external_id != ''
        """
    ).fetchall()
    return {r[0] for r in rows if r[0]}


def record_intel_seen(conn: sqlite3.Connection, external_id: str, listed_at: str) -> None:
    ext = (external_id or "").strip()
    if not ext:
        return
    conn.execute(
        """
        INSERT OR IGNORE INTO intel_seen_external(external_id, first_listed_at)
        VALUES (?, ?)
        """,
        (ext, (listed_at or "").strip()),
    )


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["is_focus"] = bool(d.get("is_focus"))
    return d


def list_intel_items(
    conn: sqlite3.Connection,
    *,
    tier: str = "",
    read_status: str = "",
    focus_only: bool = False,
    view: str = "default",
) -> list[dict[str, Any]]:
    ensure_intel_tables(conn)
    import intel_retention

    sql = "SELECT * FROM intel_items WHERE 1=1"
    params: list[Any] = []
    clause, clause_params = intel_retention.list_view_sql(view)
    sql += clause
    params.extend(clause_params)
    if tier:
        sql += " AND tier=?"
        params.append(tier)
    if read_status:
        sql += " AND read_status=?"
        params.append(read_status)
    if focus_only:
        sql += " AND is_focus=1"
    sql += " ORDER BY CASE tier WHEN 'work' THEN 0 WHEN 'company' THEN 1 ELSE 2 END, COALESCE(published_at, fetched_at, created_at) DESC"
    conn.row_factory = sqlite3.Row
    return [row_to_dict(r) for r in conn.execute(sql, params).fetchall()]


def get_intel_item(conn: sqlite3.Connection, item_id: str) -> Optional[dict[str, Any]]:
    ensure_intel_tables(conn)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM intel_items WHERE id=?", (item_id,)).fetchone()
    return row_to_dict(row) if row else None


def upsert_intel_item(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    ensure_intel_tables(conn)
    now = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    external_id = (data.get("external_id") or "").strip()
    conn.row_factory = sqlite3.Row
    item_id = (data.get("id") or ("i" + uuid.uuid4().hex[:10])).strip()
    existing = None
    if external_id:
        existing = conn.execute(
            "SELECT id, listed_at, read_at FROM intel_items WHERE external_id=?",
            (external_id,),
        ).fetchone()
    if not existing:
        existing = conn.execute(
            "SELECT id, listed_at, read_at FROM intel_items WHERE id=?",
            (item_id,),
        ).fetchone()

    is_new = existing is None
    if existing:
        item_id = existing["id"]
        listed_at = (existing["listed_at"] or "").strip() or now
        read_at = (data.get("read_at") or existing["read_at"] or "").strip()
    else:
        listed_at = now
        read_at = (data.get("read_at") or "").strip()

    tier = data.get("tier") or "work"
    if tier not in INTEL_TIERS:
        tier = "work"

    conn.execute(
        """
        INSERT INTO intel_items(
            id, tier, title, summary, body, source_url, source_name, source_type,
            read_status, is_focus, todo_id, goal_id, link_confidence,
            communication_id, external_id, published_at, fetched_at,
            listed_at, read_at, created_at, updated_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
            tier=excluded.tier, title=excluded.title, summary=excluded.summary,
            body=excluded.body, source_url=excluded.source_url,
            source_name=excluded.source_name, source_type=excluded.source_type,
            read_status=excluded.read_status, is_focus=excluded.is_focus,
            todo_id=excluded.todo_id, goal_id=excluded.goal_id,
            link_confidence=excluded.link_confidence,
            communication_id=excluded.communication_id,
            external_id=excluded.external_id,
            published_at=excluded.published_at,
            fetched_at=excluded.fetched_at,
            updated_at=excluded.updated_at
        """,
        (
            item_id,
            tier,
            (data.get("title") or "").strip() or "（无标题）",
            (data.get("summary") or "").strip(),
            (data.get("body") or "").strip(),
            (data.get("source_url") or "").strip(),
            (data.get("source_name") or "").strip(),
            (data.get("source_type") or "manual").strip(),
            (data.get("read_status") or "unread").strip(),
            1 if data.get("is_focus") else 0,
            (data.get("todo_id") or "").strip(),
            (data.get("goal_id") or "").strip(),
            (data.get("link_confidence") or "none").strip(),
            (data.get("communication_id") or "").strip(),
            external_id,
            (data.get("published_at") or "").strip(),
            (data.get("fetched_at") or now).strip(),
            listed_at,
            read_at,
            now,
            now,
        ),
    )
    conn.commit()
    if is_new and external_id:
        record_intel_seen(conn, external_id, listed_at)
    return get_intel_item(conn, item_id) or {}


def patch_intel_item(conn: sqlite3.Connection, item_id: str, fields: dict[str, Any]) -> Optional[dict[str, Any]]:
    ensure_intel_tables(conn)
    allowed = {
        "read_status",
        "is_focus",
        "todo_id",
        "goal_id",
        "title",
        "summary",
        "body",
        "tier",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return get_intel_item(conn, item_id)
    if "is_focus" in updates:
        updates["is_focus"] = 1 if updates["is_focus"] else 0
    if "read_status" in updates and updates["read_status"] not in ("read", "unread"):
        updates.pop("read_status")
    if "tier" in updates and updates["tier"] not in INTEL_TIERS:
        updates.pop("tier")
    now = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    if updates.get("read_status") == "read":
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT read_at FROM intel_items WHERE id=?", (item_id,)
        ).fetchone()
        if row and not (row["read_at"] or "").strip():
            updates["read_at"] = now
    elif updates.get("read_status") == "unread":
        updates["read_at"] = ""
    updates["updated_at"] = now
    sets = ", ".join(f"{k}=?" for k in updates)
    conn.execute(
        f"UPDATE intel_items SET {sets} WHERE id=?",
        (*updates.values(), item_id),
    )
    conn.commit()
    return get_intel_item(conn, item_id)


def delete_intel_item(conn: sqlite3.Connection, item_id: str) -> bool:
    ensure_intel_tables(conn)
    cur = conn.execute("DELETE FROM intel_items WHERE id=?", (item_id.strip(),))
    conn.commit()
    return cur.rowcount > 0


def intel_tab_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    ensure_intel_tables(conn)
    import intel_retention

    policy = intel_retention.retention_policy()
    stats: dict[str, Any] = {
        "total": 0,
        "unread": 0,
        "focus": 0,
        "archived": 0,
        "by_tier": {},
        **policy,
    }
    default_clause, default_params = intel_retention.list_view_sql("default")
    archive_clause, archive_params = intel_retention.list_view_sql("archive")
    for tier in INTEL_TIERS:
        row = conn.execute(
            "SELECT COUNT(*) AS total, SUM(CASE WHEN read_status='unread' THEN 1 ELSE 0 END) AS unread "
            "FROM intel_items WHERE tier=?" + default_clause,
            (tier, *default_params),
        ).fetchone()
        stats["by_tier"][tier] = {"total": row[0], "unread": row[1] or 0}
        stats["total"] += row[0]
        stats["unread"] += row[1] or 0
    stats["focus"] = conn.execute(
        "SELECT COUNT(*) FROM intel_items WHERE is_focus=1" + default_clause,
        default_params,
    ).fetchone()[0]
    stats["archived"] = conn.execute(
        "SELECT COUNT(*) FROM intel_items WHERE 1=1" + archive_clause,
        archive_params,
    ).fetchone()[0]
    return stats


def comm_external_id(communication_id: str) -> str:
    return f"comm:{communication_id.strip()}"


def find_intel_by_communication(
    conn: sqlite3.Connection, communication_id: str
) -> Optional[dict[str, Any]]:
    ensure_intel_tables(conn)
    cid = communication_id.strip()
    if not cid:
        return None
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT * FROM intel_items WHERE communication_id=? OR external_id=? LIMIT 1",
        (cid, comm_external_id(cid)),
    ).fetchone()
    return row_to_dict(row) if row else None


def _summary_from_communication(comm: dict[str, Any]) -> str:
    body = (comm.get("body") or "").strip()
    ai = (comm.get("ai_summary") or "").strip()
    if (comm.get("channel") or "") == "email" and ai:
        text = ai
    elif body:
        text = body.replace("\n", " ")
    else:
        text = (comm.get("title") or "").strip()
    return text[:280]


def _source_name_from_communication(comm: dict[str, Any]) -> str:
    channel = (comm.get("channel") or "feishu").strip()
    if channel == "email":
        sender = (comm.get("sender_name") or comm.get("sender_email") or "邮件").strip()
        mailbox = (comm.get("mailbox_address") or "").strip()
        return f"{sender} · {mailbox}" if mailbox else sender
    chat = (comm.get("chat_name") or "").strip()
    if chat:
        return chat
    return (comm.get("sender_name") or "飞书").strip()


def _title_from_communication(comm: dict[str, Any]) -> str:
    title = (comm.get("title") or "").strip()
    if title.startswith("📋"):
        title = title[1:].strip()
    if not title:
        title = ((comm.get("body") or "").split("\n")[0] or "").strip()[:80]
    return title or "来自沟通的资讯"


def promote_communication_to_intel(
    conn: sqlite3.Connection,
    communication_id: str,
    *,
    tier: str = "company",
) -> dict[str, Any]:
    """Manually promote a communication row into intel_items (dedupe by comm id)."""
    ensure_intel_tables(conn)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT * FROM communications WHERE id=?", (communication_id.strip(),)
    ).fetchone()
    if not row:
        raise LookupError("communication not found")
    comm = dict(row)
    existing = find_intel_by_communication(conn, communication_id)
    if existing:
        return {"created": False, "item": existing}

    if tier not in INTEL_TIERS:
        tier = "company"

    source_url = (comm.get("open_url") or "").strip()
    has_link = bool((comm.get("todo_id") or "").strip() or (comm.get("goal_id") or "").strip())
    item = upsert_intel_item(
        conn,
        {
            "tier": tier,
            "title": _title_from_communication(comm),
            "summary": _summary_from_communication(comm),
            "body": (comm.get("body") or "").strip(),
            "source_url": source_url,
            "source_name": _source_name_from_communication(comm),
            "source_type": "comm_promote",
            "read_status": "unread",
            "todo_id": (comm.get("todo_id") or "").strip(),
            "goal_id": (comm.get("goal_id") or "").strip(),
            "link_confidence": "manual" if has_link else "none",
            "communication_id": communication_id.strip(),
            "external_id": comm_external_id(communication_id),
            "published_at": (comm.get("received_at") or "").strip(),
        },
    )
    return {"created": True, "item": item}


def sync_intel_sources(conn: sqlite3.Connection) -> dict[str, Any]:
    """Intel sync: default Hermes Agent curation; fallback script bilibili-only."""
    ensure_intel_tables(conn)
    mode = os.environ.get("INTEL_SYNC_MODE", "agent").strip().lower()

    if mode == "script":
        return _sync_intel_script(conn)
    return _sync_intel_agent(conn)


def _resummarize_on_sync_enabled() -> bool:
    """Legacy 同步末尾补翻；v3 默认关（中文在 intel-sync skill 内完成）。"""
    return os.environ.get("INTEL_RESUMMARIZE_ON_SYNC", "0").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def _python_detect_enabled() -> bool:
    """Legacy: Python 预拉 RSS/B站；默认关，由 skill 扫源。"""
    return os.environ.get("INTEL_PYTHON_DETECT", "0").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def detect_source_updates(conn: sqlite3.Connection) -> dict[str, Any]:
    """Lightweight poll: which sources have new items since last seen (no Hermes)."""
    import intel_bilibili
    import intel_feeds
    import intel_hermes
    import intel_sources_catalog

    intel_sources_catalog.ensure_recommended_sources(conn)
    intel_bilibili.ensure_default_sources(conn)

    bili = intel_bilibili.collect_new_candidates(conn)
    feed_result: dict[str, Any] = {
        "candidates": [],
        "sources_with_feed": 0,
        "errors": [],
    }
    if intel_hermes._feeds_enabled():
        feed_result = intel_feeds.collect_new_candidates(conn)
    feed = feed_result.get("candidates") or []
    updates = bili + feed
    return {
        "source_updates": updates,
        "bili_updates": len(bili),
        "feed_updates": len(feed),
        "feed_sources_hit": feed_result.get("sources_with_feed", 0),
        "feed_errors": feed_result.get("errors") or [],
    }


def _sync_dry_run() -> bool:
    return os.environ.get("INTEL_SYNC_DRY_RUN", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def _sync_intel_agent(conn: sqlite3.Connection) -> dict[str, Any]:
    legacy = os.environ.get("INTEL_SYNC_LEGACY", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "v2",
    )
    if legacy:
        return _sync_intel_agent_legacy(conn)
    import intel_hermes

    ensure_intel_tables(conn)
    stats = intel_hermes.run_intel_sync_v3(conn)
    configured = conn.execute(
        "SELECT COUNT(*) FROM intel_sources WHERE enabled=1"
    ).fetchone()[0]
    stats["configured_sources"] = stats.get("configured_sources") or configured
    return stats


def _sync_intel_agent_legacy(conn: sqlite3.Connection) -> dict[str, Any]:
    import intel_hermes
    import intel_retention

    purge = (
        {"purged": 0, "retention_days": intel_retention.retention_days()}
        if _sync_dry_run()
        else intel_retention.purge_expired_intel(conn)
    )

    detected: dict[str, Any] = {
        "source_updates": [],
        "bili_updates": 0,
        "feed_updates": 0,
        "feed_sources_hit": 0,
        "feed_errors": [],
        "detect_mode": "skill",
    }
    if _python_detect_enabled():
        detected = detect_source_updates(conn)
        detected["detect_mode"] = "python"
    updates = detected["source_updates"]
    dry = _sync_dry_run()

    stats = intel_hermes.run_agent_intel_sync(conn, updates, dry_run=dry)

    agent_search: dict[str, Any] = {
        "ok": False,
        "selected": 0,
        "created": 0,
        "updated": 0,
        "skipped": True,
        "notes": "Path A 并行 Worker 已关闭，由 intel-sync skill 内补扫",
    }
    if intel_hermes._agent_search_enabled() and not dry:
        agent_search = intel_hermes.run_agent_official_search(conn)

    resummarize = {"updated": 0, "link_dumps": 0, "localized": 0}
    if _resummarize_on_sync_enabled() and not dry:
        resummarize = intel_hermes.resummarize_stale_items(conn)

    configured = conn.execute(
        "SELECT COUNT(*) FROM intel_sources WHERE enabled=1"
    ).fetchone()[0]
    return {
        "configured_sources": configured,
        "created": (stats.get("created") or 0) + (agent_search.get("created") or 0),
        "updated": (stats.get("updated") or 0) + (agent_search.get("updated") or 0),
        "purged": purge.get("purged", 0),
        "dry_run": dry,
        "rejected": stats.get("rejected", 0),
        "reject_samples": stats.get("reject_samples") or [],
        "resummarized": resummarize.get("updated", 0),
        "mode": "agent",
        "ok": stats.get("ok", True),
        "source_updates": len(updates),
        "bili_updates": detected["bili_updates"],
        "feed_updates": detected["feed_updates"],
        "feed_sources_hit": detected["feed_sources_hit"],
        "feed_errors": detected["feed_errors"],
        "detect_mode": detected.get("detect_mode", "skill"),
        "raw_candidates": len(updates),
        "selected": stats.get("selected", 0),
        "agent_search_selected": agent_search.get("selected", 0),
        "agent_search_parallelism": agent_search.get("parallelism", 0),
        "agent_search_workers": agent_search.get("workers", 0),
        "agent_search_worker_details": agent_search.get("worker_details") or [],
        "agent_search_notes": agent_search.get("notes", ""),
        "agent_search_ok": agent_search.get("ok", False),
        "notes": stats.get("notes", ""),
        "error": stats.get("error", ""),
        "message": _intel_sync_message(stats, detected, agent_search),
    }


def _intel_sync_message(
    stats: dict[str, Any],
    detected: dict[str, Any],
    agent_search: dict[str, Any],
) -> str:
    parts: list[str] = []
    if stats.get("notes"):
        parts.append(str(stats["notes"]))
    n = detected.get("source_updates") or []
    if isinstance(n, list):
        nu = len(n)
    else:
        nu = int(detected.get("feed_updates") or 0) + int(
            detected.get("bili_updates") or 0
        )
    if detected.get("detect_mode") == "python" and nu:
        parts.append(f"Python 预检 {nu} 条")
    elif nu:
        parts.append(f"预检线索 {nu} 条")
    fc = detected.get("feed_sources_hit") or 0
    if fc:
        parts.append(f"RSS {fc} 源有更新")
    if agent_search.get("selected"):
        parts.append(f"并行补扫 {agent_search['selected']} 条")
    elif agent_search.get("notes") and not agent_search.get("skipped"):
        parts.append(str(agent_search["notes"]))
    return " · ".join(parts) or "同步完成"


def _sync_intel_script(conn: sqlite3.Connection) -> dict[str, Any]:
    """Legacy direct bilibili insert with summarize + retention."""
    ensure_intel_tables(conn)
    import intel_bilibili
    import intel_hermes
    import intel_retention
    import intel_sources_catalog

    purge = intel_retention.purge_expired_intel(conn)
    intel_sources_catalog.ensure_recommended_sources(conn)
    conn.row_factory = sqlite3.Row
    sources = conn.execute(
        "SELECT * FROM intel_sources WHERE enabled=1"
    ).fetchall()
    bilibili_stats = intel_bilibili.sync_all_bilibili_sources(conn)
    resummarize = intel_hermes.resummarize_stale_items(conn)
    return {
        "configured_sources": len(sources),
        "created": bilibili_stats.get("created") or 0,
        "updated": bilibili_stats.get("updated") or 0,
        "purged": purge.get("purged", 0),
        "resummarized": resummarize.get("updated", 0),
        "mode": "script",
        "details": bilibili_stats.get("details") or [],
        "message": "脚本直写（近3天 + 摘要）",
    }
