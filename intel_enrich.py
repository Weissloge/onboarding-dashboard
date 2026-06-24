"""Enrich intel items before validation (source backfill, summary hygiene)."""
from __future__ import annotations

import json
import re
import sqlite3
from typing import Any, Optional
from urllib.parse import urlparse

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_SENTENCE_END = re.compile(r"[。！？]$")
_WEAK_TAIL = re.compile(r"(且|在|的|与|及|为|到|从|目前|最近|其中|通过|实现)$")


def source_id_from_external_id(external_id: str) -> Optional[str]:
    ext = (external_id or "").strip()
    if ext.startswith("rss:"):
        rest = ext[4:]
        if ":" not in rest:
            return None
        return rest.rsplit(":", 1)[0]
    if ext.startswith("bili:"):
        return "src-bili-ai-weekly"
    return None


def domain_from_web_external_id(external_id: str) -> Optional[str]:
    ext = (external_id or "").strip()
    if not ext.startswith("web:"):
        return None
    parts = ext.split(":", 2)
    if len(parts) < 2:
        return None
    return parts[1].strip().lower()


def _domain_index(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    """Map hostname fragment → intel_sources row."""
    out: dict[str, dict[str, Any]] = {}
    for row in conn.execute(
        "SELECT id, name, source_type, config_json FROM intel_sources WHERE enabled=1"
    ).fetchall():
        sid, name, stype, cfg_raw = row[0], row[1], row[2], row[3] or "{}"
        try:
            cfg = json.loads(cfg_raw)
        except json.JSONDecodeError:
            cfg = {}
        entry = {"id": sid, "name": name, "source_type": stype, "config": cfg}
        for key in ("site", "url", "official_url", "base_url", "feed_url"):
            val = (cfg.get(key) or "").strip()
            if not val:
                continue
            host = urlparse(val if "://" in val else f"https://{val}").netloc.lower()
            if host.startswith("www."):
                host = host[4:]
            if host:
                out[host] = entry
                # also register registrable suffix e.g. openai.com from blog.openai.com
                parts = host.split(".")
                if len(parts) >= 2:
                    out[".".join(parts[-2:])] = entry
        # explicit domain keys in config
        for dom in cfg.get("domains") or []:
            d = str(dom).strip().lower()
            if d:
                out[d.lstrip("www.")] = entry
    return out


def _lookup_source(
    conn: sqlite3.Connection,
    *,
    source_id: Optional[str] = None,
    domain: Optional[str] = None,
    domain_index: Optional[dict[str, dict[str, Any]]] = None,
) -> Optional[dict[str, Any]]:
    if source_id:
        row = conn.execute(
            "SELECT id, name, source_type, config_json FROM intel_sources WHERE id=?",
            (source_id,),
        ).fetchone()
        if row:
            try:
                cfg = json.loads(row[3] or "{}")
            except json.JSONDecodeError:
                cfg = {}
            return {
                "id": row[0],
                "name": row[1],
                "source_type": row[2],
                "config": cfg,
            }
    if domain:
        idx = domain_index if domain_index is not None else _domain_index(conn)
        dom = domain.lower().lstrip("www.")
        if dom in idx:
            return idx[dom]
        for key, entry in idx.items():
            if dom == key or dom.endswith("." + key) or key.endswith("." + dom):
                return entry
    return None


def enrich_item_metadata(
    conn: sqlite3.Connection,
    item: dict[str, Any],
    *,
    domain_index: Optional[dict[str, dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Backfill source_name / source_url / source_type from external_id or URL."""
    out = dict(item)
    ext = (out.get("external_id") or "").strip()

    if not (out.get("source_name") or "").strip():
        src_id = source_id_from_external_id(ext)
        dom = domain_from_web_external_id(ext)
        if not dom and (out.get("source_url") or "").strip():
            dom = urlparse(out["source_url"]).netloc.lower().lstrip("www.")
        row = _lookup_source(conn, source_id=src_id, domain=dom, domain_index=domain_index)
        if row:
            out["source_name"] = row["name"]
            if not (out.get("source_type") or "").strip():
                out["source_type"] = row["source_type"]
            cfg = row.get("config") or {}
            if not (out.get("source_url") or "").strip():
                for key in ("official_url", "site", "url", "base_url"):
                    u = (cfg.get(key) or "").strip()
                    if u:
                        out["source_url"] = u
                        break

    return out


def is_weak_summary(summary: str, title: str = "") -> tuple[bool, str]:
    """Heuristic: headline-style or incomplete Chinese summary."""
    summary = (summary or "").strip()
    title = (title or "").strip()
    if len(summary) < 24:
        return True, "summary too brief"
    if not _CJK_RE.search(summary):
        return True, "summary not chinese"
    if title and summary == title:
        return True, "summary equals title"
    if title and len(title) >= 8 and summary.startswith(title[: min(len(title), 20)]):
        return True, "summary echoes title"
    if not _SENTENCE_END.search(summary):
        return True, "summary missing sentence ending"
    if _WEAK_TAIL.search(summary.rstrip("。！？")):
        return True, "summary ends abruptly"
    return False, ""


def backfill_item_sources(conn: sqlite3.Connection) -> dict[str, int]:
    """Fix existing rows with empty source_name."""
    import intel_client

    intel_client.ensure_intel_tables(conn)
    idx = _domain_index(conn)
    rows = conn.execute(
        "SELECT id, external_id, source_url, source_name FROM intel_items "
        "WHERE source_name IS NULL OR source_name=''"
    ).fetchall()
    updated = 0
    for row_id, ext, url, _ in rows:
        enriched = enrich_item_metadata(
            conn,
            {"external_id": ext or "", "source_url": url or ""},
            domain_index=idx,
        )
        name = (enriched.get("source_name") or "").strip()
        if not name:
            continue
        conn.execute(
            "UPDATE intel_items SET source_name=?, updated_at=datetime('now') WHERE id=?",
            (name, row_id),
        )
        updated += 1
    conn.commit()
    return {"updated": updated, "candidates": len(rows)}
