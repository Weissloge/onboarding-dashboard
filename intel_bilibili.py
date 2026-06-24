"""Bilibili 合集/系列 → 资讯 (intel_items) sync.

实现参考 Hermes skills:
- data/skills/search/bilibili-video-extract (ugc_season + view API)
- data/skills/search/llm-knowledge-graph/scripts/fetch_episodes.py
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

logger = logging.getLogger("onboarding.intel.bilibili")

UA = "Mozilla/5.0"
VIEW_API = "https://api.bilibili.com/x/web-interface/view?bvid={bvid}"

DEFAULT_AI_WEEKLY_SOURCE = {
    "id": "src-bili-ai-weekly",
    "tier": "work",
    "source_type": "bilibili",
    "name": "AI 大模型周报 · Akinokoe",
    "config_json": {
        "seed_bvid": "BV1kwE165E5P",
        "up_name": "Akinokoe",
        "series_mode": "ugc_season",
        "title_keywords": ["大模型周报", "AI 大模型周报", "产业周报", "AI周报"],
        "is_focus": True,
        "topics": ["人工智能", "大模型"],
        "fetch_delay_sec": 0.45,
        "max_new_per_sync": 5,
        "recent_days": 3,
    },
}


def parse_bvid(url_or_bvid: str) -> str:
    text = (url_or_bvid or "").strip()
    m = re.search(r"(BV[0-9A-Za-z]+)", text, re.I)
    return m.group(1) if m else ""


def _fetch_json(url: str, *, timeout: int = 20) -> dict[str, Any]:
    req = Request(url, headers={"User-Agent": UA})
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def fetch_video(bvid: str) -> dict[str, Any]:
    bvid = parse_bvid(bvid)
    if not bvid:
        raise ValueError("invalid bvid")
    data = _fetch_json(VIEW_API.format(bvid=bvid))
    if data.get("code") != 0:
        raise RuntimeError(data.get("message") or "bilibili view api failed")
    return data.get("data") or {}


def extract_series_episodes(video_data: dict[str, Any]) -> list[dict[str, Any]]:
    """From Hermes bilibili-video-extract: ugc_season episode list."""
    ugc = video_data.get("ugc_season")
    if not ugc:
        return []
    episodes: list[dict[str, Any]] = []
    for section in ugc.get("sections") or []:
        for ep in section.get("episodes") or []:
            arc = ep.get("arc") or {}
            episodes.append(
                {
                    "title": (ep.get("title") or "").replace("\n", " ").strip(),
                    "bvid": (ep.get("bvid") or "").strip(),
                    "pubdate": arc.get("pubdate") or 0,
                    "duration": arc.get("duration") or 0,
                }
            )
    return episodes


def list_series_episodes(seed_bvid: str) -> tuple[str, list[dict[str, Any]]]:
    """One API call: series title + all episode stubs from ugc_season."""
    seed = fetch_video(seed_bvid)
    season_title = ((seed.get("ugc_season") or {}).get("title") or "").strip()
    episodes = extract_series_episodes(seed)
    episodes.sort(key=lambda x: x.get("pubdate") or 0, reverse=True)
    return season_title, episodes


def _title_matches(title: str, keywords: list[str]) -> bool:
    title = (title or "").strip()
    if not keywords:
        return True
    return any(kw and kw in title for kw in keywords)


def _pubdate_iso(ts: int | float | str) -> str:
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return ""


def _summary_from_desc(desc: str, *, max_len: int = 280) -> str:
    """Placeholder; real summary from intel_summarize after collect."""
    return ""


def _within_recent_days(pubdate: int | float, days: int) -> bool:
    if not pubdate:
        return True
    try:
        from time import time

        return int(pubdate) >= int(time()) - days * 86400
    except (TypeError, ValueError):
        return True


def video_to_intel_item(
    video: dict[str, Any],
    *,
    tier: str,
    source_name: str,
    is_focus: bool = False,
) -> dict[str, Any]:
    bvid = (video.get("bvid") or "").strip()
    title = (video.get("title") or "").replace("\n", " ").strip()
    desc = (video.get("desc") or video.get("description") or "").strip()
    pubdate = video.get("pubdate") or video.get("created") or 0
    return {
        "tier": tier,
        "title": title or bvid,
        "summary": _summary_from_desc(desc),
        "body": desc,
        "source_url": f"https://www.bilibili.com/video/{bvid}" if bvid else "",
        "source_name": source_name,
        "source_type": "bilibili",
        "read_status": "unread",
        "is_focus": is_focus,
        "external_id": f"bili:{bvid}" if bvid else "",
        "published_at": _pubdate_iso(pubdate),
    }


def ensure_default_sources(conn: sqlite3.Connection) -> int:
    """Seed built-in intel sources (idempotent)."""
    import intel_client

    intel_client.ensure_intel_tables(conn)
    seeded = 0
    old_id, new_id = "isbili-ai-weekly", DEFAULT_AI_WEEKLY_SOURCE["id"]
    if conn.execute("SELECT 1 FROM intel_sources WHERE id=?", (new_id,)).fetchone():
        conn.execute("DELETE FROM intel_sources WHERE id=?", (old_id,))
    elif conn.execute("SELECT 1 FROM intel_sources WHERE id=?", (old_id,)).fetchone():
        conn.execute("UPDATE intel_sources SET id=? WHERE id=?", (new_id, old_id))
    for spec in (DEFAULT_AI_WEEKLY_SOURCE,):
        cfg = json.dumps(spec["config_json"], ensure_ascii=False)
        existing = conn.execute(
            "SELECT id FROM intel_sources WHERE id=?", (spec["id"],)
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE intel_sources SET tier=?, source_type=?, name=?, config_json=?,
                    enabled=1, updated_at=datetime('now')
                WHERE id=?
                """,
                (spec["tier"], spec["source_type"], spec["name"], cfg, spec["id"]),
            )
        else:
            conn.execute(
                """
                INSERT INTO intel_sources(id, tier, source_type, name, config_json, enabled)
                VALUES (?,?,?,?,?,1)
                """,
                (spec["id"], spec["tier"], spec["source_type"], spec["name"], cfg),
            )
            seeded += 1
    conn.commit()
    return seeded


def _known_external_ids(conn: sqlite3.Connection, prefix: str = "bili:") -> set[str]:
    import intel_client

    return {x for x in intel_client.known_intel_external_ids(conn) if x.startswith(prefix)}


def collect_new_candidates(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Fetch detail for episodes not yet in DB; return agent-ready candidates (no insert)."""
    ensure_default_sources(conn)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT * FROM intel_sources WHERE id=? AND enabled=1",
        (DEFAULT_AI_WEEKLY_SOURCE["id"],),
    ).fetchone()
    if not row:
        return []

    src = dict(row)
    cfg = json.loads(src.get("config_json") or "{}")
    seed_bvid = parse_bvid(str(cfg.get("seed_bvid") or ""))
    if not seed_bvid:
        return []

    keywords = cfg.get("title_keywords") or []
    is_focus = bool(cfg.get("is_focus"))
    tier = src.get("tier") or "work"
    delay = float(cfg.get("fetch_delay_sec") or 0.45)
    max_new = int(cfg.get("max_new_per_sync") or 5)
    import intel_retention

    recent_days = int(cfg.get("recent_days") or intel_retention.retention_days())
    up_name = (cfg.get("up_name") or "Akinokoe").strip()

    try:
        season_title, episodes = list_series_episodes(seed_bvid)
    except (HTTPError, URLError, RuntimeError, json.JSONDecodeError, ValueError) as e:
        logger.warning("bilibili collect list failed: %s", e)
        return []

    matched = [
        ep
        for ep in episodes
        if ep.get("bvid")
        and _title_matches(ep.get("title") or "", keywords)
        and _within_recent_days(ep.get("pubdate") or 0, recent_days)
    ]
    source_name = src.get("name") or (f"{season_title} · {up_name}" if season_title else up_name)
    known = _known_external_ids(conn)
    pending = [ep for ep in matched if f"bili:{ep['bvid']}" not in known][:max_new]

    candidates: list[dict[str, Any]] = []
    for i, ep in enumerate(pending):
        bvid = ep["bvid"]
        try:
            detail = fetch_video(bvid)
            item = video_to_intel_item(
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
            item["suggested_tier"] = tier
            candidates.append(item)
        except (HTTPError, URLError, RuntimeError, json.JSONDecodeError) as e:
            logger.warning("bilibili collect detail %s: %s", bvid, e)
        if i < len(pending) - 1 and delay > 0:
            time.sleep(delay)
    return candidates


def sync_bilibili_source(
    conn: sqlite3.Connection,
    source_row: sqlite3.Row | dict[str, Any],
) -> dict[str, Any]:
    import intel_client

    src = dict(source_row)
    cfg = json.loads(src.get("config_json") or "{}")
    seed_bvid = parse_bvid(str(cfg.get("seed_bvid") or ""))
    if not seed_bvid:
        return {"source_id": src.get("id"), "error": "missing seed_bvid", "created": 0, "updated": 0}

    keywords = cfg.get("title_keywords") or []
    is_focus = bool(cfg.get("is_focus"))
    tier = src.get("tier") or "work"
    delay = float(cfg.get("fetch_delay_sec") or 0.45)
    max_new = int(cfg.get("max_new_per_sync") or 5)
    import intel_retention

    recent_days = int(cfg.get("recent_days") or intel_retention.retention_days())
    up_name = (cfg.get("up_name") or "Akinokoe").strip()

    try:
        season_title, episodes = list_series_episodes(seed_bvid)
    except (HTTPError, URLError, RuntimeError, json.JSONDecodeError, ValueError) as e:
        logger.warning("bilibili series list failed for %s: %s", src.get("id"), e)
        return {"source_id": src.get("id"), "error": str(e), "created": 0, "updated": 0}

    matched = [
        ep
        for ep in episodes
        if ep.get("bvid")
        and _title_matches(ep.get("title") or "", keywords)
        and _within_recent_days(ep.get("pubdate") or 0, recent_days)
    ]
    source_name = src.get("name") or (f"{season_title} · {up_name}" if season_title else up_name)

    known = _known_external_ids(conn)
    pending = [ep for ep in matched if f"bili:{ep['bvid']}" not in known]
    to_fetch = pending[:max_new]

    created = 0
    updated = 0
    fetch_errors: list[str] = []

    for i, ep in enumerate(to_fetch):
        bvid = ep["bvid"]
        try:
            detail = fetch_video(bvid)
            item_data = video_to_intel_item(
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
        except (HTTPError, URLError, RuntimeError, json.JSONDecodeError) as e:
            fetch_errors.append(f"{bvid}: {e}")
            logger.warning("bilibili detail fetch failed %s: %s", bvid, e)
            continue

        if not item_data.get("external_id"):
            continue
        import intel_summarize

        item_data = intel_summarize.enrich_item_text(item_data)
        existing = conn.execute(
            "SELECT id, read_status FROM intel_items WHERE external_id=?",
            (item_data["external_id"],),
        ).fetchone()
        if existing:
            item_data["read_status"] = existing[1]
            updated += 1
        else:
            created += 1
        intel_client.upsert_intel_item(conn, item_data)

        if i < len(to_fetch) - 1 and delay > 0:
            time.sleep(delay)

    now = datetime.utcnow().isoformat(timespec="seconds") + "Z"
    conn.execute(
        "UPDATE intel_sources SET last_sync_at=?, updated_at=datetime('now') WHERE id=?",
        (now, src.get("id")),
    )
    conn.commit()
    return {
        "source_id": src.get("id"),
        "source_name": source_name,
        "season_title": season_title,
        "series_episodes": len(episodes),
        "matched": len(matched),
        "pending_new": len(pending),
        "fetched": len(to_fetch),
        "created": created,
        "updated": updated,
        "errors": fetch_errors[:5],
    }


def sync_all_bilibili_sources(conn: sqlite3.Connection) -> dict[str, Any]:
    ensure_default_sources(conn)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM intel_sources WHERE enabled=1 AND source_type='bilibili'"
    ).fetchall()
    results = []
    total_created = 0
    total_updated = 0
    for row in rows:
        stat = sync_bilibili_source(conn, row)
        results.append(stat)
        total_created += stat.get("created") or 0
        total_updated += stat.get("updated") or 0
    return {
        "sources": len(rows),
        "created": total_created,
        "updated": total_updated,
        "details": results,
    }
