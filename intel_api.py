"""HTTP handlers for intel v3 — consumed by onboarding-intel-sync skill via intel-api.sh."""
from __future__ import annotations

import json
import sqlite3
from typing import Any, Optional

import intel_client
import intel_retention


def get_sync_context(conn: sqlite3.Connection) -> dict[str, Any]:
    import intel_focus_areas
    import intel_hermes
    import intel_user_focus

    ctx = intel_hermes.build_sync_context(conn)
    ctx["user_focus"] = intel_user_focus.default_user_focus()
    ctx["retention_days"] = intel_retention.retention_days()
    ctx["focus_areas_registry"] = intel_focus_areas.registry_summary()
    return ctx


def purge_expired(conn: sqlite3.Connection) -> dict[str, Any]:
    intel_client.ensure_intel_tables(conn)
    return intel_retention.purge_expired_intel(conn)


def get_focus_areas_registry() -> dict[str, Any]:
    import intel_focus_areas

    return intel_focus_areas.registry_summary()


def seed_sources(conn: sqlite3.Connection) -> dict[str, Any]:
    import intel_bilibili
    import intel_sources_catalog

    intel_client.ensure_intel_tables(conn)
    intel_bilibili.ensure_default_sources(conn)
    added = intel_sources_catalog.ensure_recommended_sources(conn)
    count = conn.execute(
        "SELECT COUNT(*) FROM intel_sources WHERE enabled=1"
    ).fetchone()[0]
    return {"seeded_new": added, "configured_sources": count}


def list_sources(conn: sqlite3.Connection, *, enabled_only: bool = True) -> list[dict[str, Any]]:
    intel_client.ensure_intel_tables(conn)
    sql = "SELECT id,name,source_type,tier,config_json,enabled,last_sync_at FROM intel_sources"
    if enabled_only:
        sql += " WHERE enabled=1"
    sql += " ORDER BY tier, name"
    rows = conn.execute(sql).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        out.append(
            {
                "id": r[0],
                "name": r[1],
                "source_type": r[2],
                "tier": r[3],
                "config": json.loads(r[4] or "{}"),
                "enabled": bool(r[5]),
                "last_sync_at": r[6] or "",
            }
        )
    return out


def upsert_source(conn: sqlite3.Connection, spec: dict[str, Any]) -> dict[str, Any]:
    intel_client.ensure_intel_tables(conn)
    sid = (spec.get("id") or "").strip()
    if not sid:
        raise ValueError("id required")
    tier = (spec.get("tier") or "work").strip()
    source_type = (spec.get("source_type") or "manual").strip()
    name = (spec.get("name") or sid).strip()
    cfg = spec.get("config") or spec.get("config_json") or {}
    if isinstance(cfg, str):
        cfg = json.loads(cfg or "{}")
    enabled = 1 if spec.get("enabled", True) else 0
    cfg_json = json.dumps(cfg, ensure_ascii=False)
    existing = conn.execute("SELECT id FROM intel_sources WHERE id=?", (sid,)).fetchone()
    if existing:
        conn.execute(
            """
            UPDATE intel_sources SET tier=?, source_type=?, name=?, config_json=?,
                enabled=?, updated_at=datetime('now')
            WHERE id=?
            """,
            (tier, source_type, name, cfg_json, enabled, sid),
        )
        created = False
    else:
        conn.execute(
            """
            INSERT INTO intel_sources(id, tier, source_type, name, config_json, enabled)
            VALUES (?,?,?,?,?,?)
            """,
            (sid, tier, source_type, name, cfg_json, enabled),
        )
        created = True
    conn.commit()
    return {"id": sid, "created": created}


def batch_import_items(
    conn: sqlite3.Connection,
    items: list[dict[str, Any]],
    *,
    dry_run: bool = False,
    user_focus: Optional[list[str]] = None,
    enrich: bool = False,
) -> dict[str, Any]:
    import intel_hermes

    intel_client.ensure_intel_tables(conn)
    return intel_hermes.import_agent_items(
        conn, items, user_focus=user_focus, dry_run=dry_run, enrich=enrich
    )
