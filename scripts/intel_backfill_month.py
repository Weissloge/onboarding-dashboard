#!/usr/bin/env python3
"""Backfill intel for the last N days (default 30).

1. B站 AI 大模型周报 — 拉取窗口内全部未入库期数，Hermes/规则摘要
2. RSS / 官网候选 — 走 sync_intel_sources（Agent 策展 + is_focus 价值过滤）

Usage:
  INTEL_BACKFILL_DAYS=30 python3 scripts/intel_backfill_month.py
  # 同步将 INTEL_RETENTION_DAYS 设为同值，避免入库后被 purge
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _load_env() -> None:
    env_path = os.path.join(ROOT, ".env")
    if not os.path.isfile(env_path):
        return
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


def backfill_bilibili_weeklies(conn: sqlite3.Connection, days: int) -> dict[str, int]:
    """Insert missing weekly report episodes within `days` (bypass daily sync cap)."""
    import intel_bilibili as bili
    import intel_client
    import intel_summarize

    bili.ensure_default_sources(conn)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT * FROM intel_sources WHERE id=? AND enabled=1",
        (bili.DEFAULT_AI_WEEKLY_SOURCE["id"],),
    ).fetchone()
    if not row:
        return {"error": "bilibili source disabled", "created": 0, "updated": 0, "fetched": 0}

    src = dict(row)
    cfg = json.loads(src.get("config_json") or "{}")
    seed_bvid = bili.parse_bvid(str(cfg.get("seed_bvid") or ""))
    if not seed_bvid:
        return {"error": "missing seed_bvid", "created": 0, "updated": 0, "fetched": 0}

    keywords = cfg.get("title_keywords") or []
    is_focus = bool(cfg.get("is_focus"))
    tier = src.get("tier") or "work"
    delay = float(cfg.get("fetch_delay_sec") or 0.45)
    up_name = (cfg.get("up_name") or "Akinokoe").strip()

    season_title, episodes = bili.list_series_episodes(seed_bvid)
    matched = [
        ep
        for ep in episodes
        if ep.get("bvid")
        and bili._title_matches(ep.get("title") or "", keywords)
        and bili._within_recent_days(ep.get("pubdate") or 0, days)
    ]
    source_name = src.get("name") or (
        f"{season_title} · {up_name}" if season_title else up_name
    )
    known = bili._known_external_ids(conn)
    pending = [ep for ep in matched if f"bili:{ep['bvid']}" not in known]

    created = updated = errors = 0
    for i, ep in enumerate(pending):
        bvid = ep["bvid"]
        try:
            detail = bili.fetch_video(bvid)
            item = bili.video_to_intel_item(
                {
                    "bvid": bvid,
                    "title": detail.get("title") or ep.get("title"),
                    "desc": detail.get("desc") or "",
                    "pubdate": ep.get("pubdate") or detail.get("pubdate") or 0,
                },
                tier=tier,
                source_name=source_name,
                is_focus=is_focus,
            )
            item = intel_summarize.enrich_item_text(item)
            ext = item.get("external_id") or ""
            existing = conn.execute(
                "SELECT id, read_status FROM intel_items WHERE external_id=?",
                (ext,),
            ).fetchone()
            if existing:
                item["read_status"] = existing[1]
                updated += 1
            else:
                created += 1
            intel_client.upsert_intel_item(conn, item)
        except Exception as e:
            errors += 1
            print(f"  WARN bilibili {bvid}: {e}", file=sys.stderr)
        if i < len(pending) - 1 and delay > 0:
            time.sleep(delay)

    return {
        "matched_in_window": len(matched),
        "pending_new": len(pending),
        "created": created,
        "updated": updated,
        "errors": errors,
    }


def main() -> int:
    _load_env()
    days = int(os.environ.get("INTEL_BACKFILL_DAYS", "30"))
    os.environ["INTEL_RETENTION_DAYS"] = str(days)

    db = os.environ.get("DB_PATH", os.path.join(ROOT, "data.db"))
    conn = sqlite3.connect(db, timeout=60.0)
    conn.execute("PRAGMA busy_timeout=60000")

    import intel_client
    import intel_sources_catalog

    intel_sources_catalog.ensure_recommended_sources(conn)

    print(f"=== intel backfill: last {days} days ===", flush=True)
    print("Step 1/2: B站周报 …", flush=True)
    bili_stats = backfill_bilibili_weeklies(conn, days)
    print(json.dumps({"bilibili": bili_stats}, ensure_ascii=False), flush=True)

    print("Step 2/2: RSS + Agent 策展/sync …", flush=True)
    sync_stats = intel_client.sync_intel_sources(conn)

    total = conn.execute("SELECT COUNT(*) FROM intel_items").fetchone()[0]
    focus = conn.execute(
        "SELECT COUNT(*) FROM intel_items WHERE is_focus=1"
    ).fetchone()[0]
    conn.close()

    out = {
        "backfill_days": days,
        "retention_days": days,
        "bilibili": bili_stats,
        "sync": sync_stats,
        "totals": {"items": total, "focus": focus},
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if sync_stats.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
