"""Hermes Agent–driven intel curation (see skills/intel-sync/SKILL.md)."""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Optional

import hermes_client
import intel_summarize

logger = logging.getLogger("onboarding.intel.hermes")

SKILL_INTEL_SYNC = "onboarding-intel-sync"
SKILL_SEARCH_ONE = "search-one-source"
ITEMS_JSON_RE = re.compile(r"\{[^{}]*\"items\"[^{}]*\[.*\].*\}", re.DOTALL)

NO_RSS_OFFICIAL_SOURCES = [
    "src-anthropic",
    "src-mistral",
    "src-meta-ai",
    "src-xai",
    "src-deepseek",
    "src-claude",
    "src-qwen",
    "src-zhipu",
    "src-hunyuan",
    "src-kimi",
    "src-minimax",
    "src-baichuan",
    "src-bytedance-seed",
    "src-tiangong",
    "src-kling",
    "src-vidu",
    "src-ycloud",
    "src-qipeng",
    "src-yunpian",
    "src-simboss",
    "src-qipeng-group-media",
    "src-qipeng-overseas",
]


def _hermes_timeout() -> int:
    """Skill 扫源+策展默认 15min；可通过 INTEL_HERMES_TIMEOUT 调至 1200（20min）。"""
    try:
        return max(60, int(os.environ.get("INTEL_HERMES_TIMEOUT", "900")))
    except ValueError:
        return 900


def _skill_max_attempts() -> int:
    """写库校验失败时最多重跑 skill 次数（含首次，默认 2）。"""
    try:
        return max(1, min(3, int(os.environ.get("INTEL_SKILL_MAX_ATTEMPTS", "2"))))
    except ValueError:
        return 2


def _agent_search_enabled() -> bool:
    """Legacy parallel Path A workers; default off — intel-sync skill owns补扫."""
    return os.environ.get("INTEL_AGENT_SEARCH", "0").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def _feeds_enabled() -> bool:
    return os.environ.get("INTEL_FEEDS_ENABLED", "1").strip().lower() not in (
        "0",
        "false",
        "no",
    )


def _run_hermes_skill(
    skill_name: str,
    payload: dict[str, Any],
    *,
    label: str = "intel",
    runtime_note: str = "",
) -> Optional[dict[str, Any]]:
    if os.environ.get("HERMES_INTEL_DISABLED", "").strip().lower() in ("1", "true", "yes"):
        return None
    instruction = (
        "输入 JSON：\n"
        + json.dumps(payload, ensure_ascii=False)
        + "\n\n请按 SKILL 要求输出一行 JSON。"
        + "【硬性要求】每条 title 格式 `{source_name} - {中文总结}`，品牌名勿翻译（OpenAI/MiniMax/Claude 等）；"
        "summary、body 必须简体中文；"
        "raw_candidates 为英文源时也须中文概括，禁止复制英文 Abstract。"
        + (
            " source_updates 为空：你必须自行遍历 sources 查近 retention_days 天新内容。"
            if payload.get("detect_updates_in_skill")
            else ""
        )
    )
    retry = payload.get("validation_retry")
    if isinstance(retry, dict) and retry.get("reject_samples"):
        instruction += (
            f"\n\n【校验重试 {retry.get('attempt', 2)}/{retry.get('max_attempts', 2)}】"
            "上次输出有条目未通过写库校验（见 validation_retry.reject_samples），"
            "请修正 title/summary/body（title 为 `{品牌} - {总结}`、品牌勿译、summary/body 简体中文、字段完整、无链接堆砌）后重新输出完整 items JSON。"
        )
    timeout = _hermes_timeout()
    answer, _ = hermes_client.run_headless_skill(
        skill_name,
        instruction,
        timeout=timeout,
        prefer_stream=True,
        runtime_note=runtime_note,
        context_suffix=label,
    )
    if not answer:
        logger.warning("hermes %s empty response", label)
        return None
    return _parse_agent_response(answer)


def _run_hermes_intel(
    payload: dict[str, Any],
    *,
    runtime_note: str = "",
) -> Optional[dict[str, Any]]:
    return _run_hermes_skill(
        SKILL_INTEL_SYNC,
        payload,
        label="onboarding-intel-sync",
        runtime_note=runtime_note,
    )


def _parse_agent_response(text: str) -> Optional[dict[str, Any]]:
    if not text:
        return None
    text = text.strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            return data
    except json.JSONDecodeError:
        pass
    match = ITEMS_JSON_RE.search(text)
    if match:
        try:
            data = json.loads(match.group(0))
            if isinstance(data.get("items"), list):
                return data
        except json.JSONDecodeError:
            pass
    start = text.rfind("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            data = json.loads(text[start : end + 1])
            if isinstance(data.get("items"), list):
                return data
        except json.JSONDecodeError:
            pass
    return None


def run_agent_official_search(
    conn: sqlite3.Connection,
    *,
    user_focus: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Path A — parallel Hermes web_search per source (see intel-official-search skill)."""
    import intel_agent_search

    return intel_agent_search.run_parallel_official_search(conn, user_focus=user_focus)


def build_sync_context(conn: sqlite3.Connection) -> dict[str, Any]:
    """Context bundle for v3 skill (via /api/internal/intel/context)."""
    return _load_context(conn)


def _load_context(conn: sqlite3.Connection) -> dict[str, Any]:
    conn.row_factory = sqlite3.Row
    goals = [
        dict(r)
        for r in conn.execute(
            "SELECT id,title,level,status FROM goals WHERE status='active' ORDER BY updated_at DESC LIMIT 20"
        ).fetchall()
    ]
    todos = [
        dict(r)
        for r in conn.execute(
            "SELECT id,title,stage,goal_id FROM todos WHERE stage!='done' ORDER BY updated_at DESC LIMIT 30"
        ).fetchall()
    ]
    sources = [
        {
            "id": r["id"],
            "name": r["name"],
            "source_type": r["source_type"],
            "tier": r["tier"],
            "config": json.loads(r["config_json"] or "{}"),
        }
        for r in conn.execute(
            "SELECT id,name,source_type,tier,config_json FROM intel_sources WHERE enabled=1"
        ).fetchall()
    ]
    import intel_client

    existing = list(intel_client.known_intel_external_ids(conn))
    return {
        "goals": goals,
        "todos": todos,
        "sources": sources,
        "existing_external_ids": existing,
    }


def _coerce_text(value: Any) -> str:
    """Skill JSON may send body as list[str]; normalize before validate/upsert."""
    if value is None:
        return ""
    if isinstance(value, list):
        parts = [str(x).strip() for x in value if str(x).strip()]
        return "\n".join(parts)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value).strip()


def _sanitize_intel_item(raw: dict[str, Any]) -> dict[str, Any]:
    item = dict(raw)
    for key in (
        "title",
        "summary",
        "body",
        "source_name",
        "source_url",
        "published_at",
        "external_id",
        "source_type",
        "tier",
    ):
        if key in item:
            item[key] = _coerce_text(item.get(key))
    if item.get("is_focus") not in (0, 1, True, False):
        item["is_focus"] = bool(item.get("is_focus"))
    return item


def import_agent_items(
    conn: sqlite3.Connection,
    items: list[dict[str, Any]],
    *,
    user_focus: Optional[list[str]] = None,
    dry_run: bool = False,
    enrich: bool = False,
) -> dict[str, int]:
    """Import skill items. v3 batch 默认 enrich=False — 中文成稿由 intel-sync skill 负责。"""
    import intel_client
    import intel_validate

    intel_client.ensure_intel_tables(conn)
    created = 0
    updated = 0
    rejected = 0
    reject_samples: list[dict[str, str]] = []
    import intel_user_focus

    focus = user_focus or intel_user_focus.default_user_focus()
    import intel_enrich

    domain_index = intel_enrich._domain_index(conn)
    for raw in items:
        if not isinstance(raw, dict):
            rejected += 1
            continue
        item = _sanitize_intel_item(raw)
        item = (
            intel_summarize.enrich_item_text(item, user_focus=focus)
            if enrich
            else item
        )
        item["title"] = intel_summarize.normalize_intel_title(
            item.get("title") or "",
            item.get("summary") or "",
            item.get("source_name") or "",
        )
        item["summary"] = intel_summarize.fix_brand_terms(item.get("summary") or "")
        item = intel_enrich.enrich_item_metadata(conn, item, domain_index=domain_index)
        ok, reason = intel_validate.validate_intel_item(item)
        if not ok:
            rejected += 1
            if len(reject_samples) < 8:
                reject_samples.append(
                    {
                        "external_id": (item.get("external_id") or "")[:80],
                        "reason": reason,
                    }
                )
            logger.warning("intel item rejected: %s — %s", item.get("external_id"), reason)
            continue
        ext = (item.get("external_id") or "").strip()
        if not ext:
            rejected += 1
            continue
        if dry_run:
            created += 1
            continue
        existing = conn.execute(
            "SELECT id, read_status FROM intel_items WHERE external_id=?",
            (ext,),
        ).fetchone()
        if not existing and conn.execute(
            "SELECT 1 FROM intel_seen_external WHERE external_id=?", (ext,)
        ).fetchone():
            continue
        data = {
            "tier": item.get("tier") or "work",
            "title": item.get("title") or "",
            "summary": item.get("summary") or "",
            "body": item.get("body") or "",
            "source_url": item.get("source_url") or "",
            "source_name": item.get("source_name") or "",
            "source_type": item.get("source_type") or "manual",
            "read_status": item.get("read_status") or "unread",
            "is_focus": bool(item.get("is_focus")),
            "todo_id": item.get("todo_id") or "",
            "goal_id": item.get("goal_id") or "",
            "link_confidence": item.get("link_confidence") or "none",
            "external_id": ext,
            "published_at": item.get("published_at") or "",
        }
        if existing:
            data["read_status"] = existing[1]
            updated += 1
        else:
            created += 1
        intel_client.upsert_intel_item(conn, data)
    return {
        "created": created,
        "updated": updated,
        "rejected": rejected,
        "reject_samples": reject_samples,
    }


def resummarize_stale_items(conn: sqlite3.Connection) -> dict[str, int]:
    """Fix link dumps and English-only summaries."""
    link = resummarize_link_dump_items(conn)
    zh = intel_summarize.resummarize_non_chinese_items(conn)
    return {
        "updated": (link.get("updated") or 0) + (zh.get("updated") or 0),
        "link_dumps": link.get("updated", 0),
        "localized": zh.get("updated", 0),
    }


def resummarize_link_dump_items(conn: sqlite3.Connection) -> dict[str, int]:
    """Fix existing items that still show raw URL lists."""
    import intel_retention

    conn.row_factory = sqlite3.Row
    clause, params = intel_retention.retention_sql_clause()
    rows = conn.execute(
        "SELECT * FROM intel_items WHERE 1=1" + clause,
        params,
    ).fetchall()
    updated = 0
    for row in rows:
        item = dict(row)
        body = item.get("body") or ""
        summary = item.get("summary") or ""
        if not intel_summarize.is_link_dump(body) and not intel_summarize.is_link_dump(summary):
            continue
        enriched = intel_summarize.enrich_item_text(item)
        if enriched.get("summary") == summary and enriched.get("body") == body:
            continue
        conn.execute(
            "UPDATE intel_items SET summary=?, body=?, updated_at=datetime('now') WHERE id=?",
            (enriched.get("summary") or "", enriched.get("body") or "", item["id"]),
        )
        updated += 1
    conn.commit()
    return {"updated": updated}


def run_agent_intel_sync(
    conn: sqlite3.Connection,
    source_updates: list[dict[str, Any]],
    *,
    user_focus: Optional[list[str]] = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Hermes skill curates + 中文 → validate → import."""
    import intel_retention
    import intel_sources_catalog

    intel_sources_catalog.ensure_recommended_sources(conn)
    import intel_bilibili

    intel_bilibili.ensure_default_sources(conn)
    ctx = _load_context(conn)
    import intel_user_focus

    focus = user_focus or intel_user_focus.default_user_focus()

    payload = {
        "user_focus": focus,
        "goals": ctx["goals"],
        "todos": ctx["todos"],
        "sources": ctx["sources"],
        "source_updates": source_updates,
        "raw_candidates": source_updates,
        "existing_external_ids": ctx["existing_external_ids"],
        "retention_days": intel_retention.retention_days(),
        "detect_updates_in_skill": len(source_updates) == 0,
    }

    max_attempts = _skill_max_attempts()
    last_agent_out: Optional[dict[str, Any]] = None
    last_stats: dict[str, Any] = {}
    skill_attempts = 0

    for attempt in range(1, max_attempts + 1):
        skill_attempts = attempt
        attempt_payload = dict(payload)
        if attempt > 1 and last_stats.get("reject_samples"):
            attempt_payload["validation_retry"] = {
                "attempt": attempt,
                "max_attempts": max_attempts,
                "reject_samples": last_stats.get("reject_samples") or [],
            }

        agent_out = _run_hermes_intel(
            attempt_payload,
            runtime_note=f"intel-sync {attempt}/{max_attempts}",
        )
        if not agent_out:
            logger.warning(
                "intel-sync skill empty (attempt %d/%d, source_updates=%d)",
                attempt,
                max_attempts,
                len(source_updates),
            )
            continue

        last_agent_out = agent_out
        last_stats = import_agent_items(
            conn,
            agent_out.get("items") or [],
            user_focus=focus,
            dry_run=dry_run,
            enrich=False,
        )
        rejected = int(last_stats.get("rejected") or 0)
        if rejected == 0 or attempt >= max_attempts:
            notes = agent_out.get("notes", "")
            if rejected > 0 and attempt >= max_attempts:
                notes = (
                    f"{notes} · {rejected} 条校验未通过（已重试 {max_attempts} 次）"
                ).strip(" ·")
            return {
                "mode": "agent",
                "ok": True,
                "skill_attempts": skill_attempts,
                "source_updates": len(source_updates),
                "raw_candidates": len(source_updates),
                "selected": len(agent_out.get("items") or []),
                "skipped": agent_out.get("skipped", 0),
                "notes": notes,
                **last_stats,
            }

        logger.info(
            "intel-sync validation rejected %d items, retry skill (%d/%d)",
            rejected,
            attempt + 1,
            max_attempts,
        )

    logger.warning(
        "intel-sync skill failed after %d attempt(s) (source_updates=%d)",
        skill_attempts,
        len(source_updates),
    )
    if last_agent_out and last_stats:
        return {
            "mode": "agent",
            "ok": True,
            "skill_attempts": skill_attempts,
            "source_updates": len(source_updates),
            "raw_candidates": len(source_updates),
            "selected": len(last_agent_out.get("items") or []),
            "skipped": last_agent_out.get("skipped", 0),
            "notes": last_agent_out.get("notes", ""),
            **last_stats,
        }

    return {
        "mode": "agent",
        "ok": False,
        "skill_attempts": skill_attempts,
        "source_updates": len(source_updates),
        "raw_candidates": len(source_updates),
        "selected": 0,
        "skipped": 0,
        "notes": "Hermes 未响应，本轮不入库",
        "created": 0,
        "updated": 0,
    }


# Worker entry for intel_agent_search
_run_hermes_skill_worker = _run_hermes_skill

SUMMARY_JSON_RE = re.compile(
    r"\{[^{}]*\"ok\"[^{}]*(\"created\"|\"purged\"|\"notes\")[^{}]*\}",
    re.DOTALL,
)


def _strip_md_fenced_json(text: str) -> str:
    """Hermes 常返回 ```json ... ```，去掉围栏再 parse。"""
    t = text.strip()
    if not t.startswith("```"):
        return t
    lines = t.splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def _parse_v3_summary(text: str) -> Optional[dict[str, Any]]:
    if not text:
        return None
    text = _strip_md_fenced_json(text.strip())
    try:
        data = json.loads(text)
        if isinstance(data, dict) and "ok" in data:
            return data
    except json.JSONDecodeError:
        pass
    for pattern in (SUMMARY_JSON_RE, ITEMS_JSON_RE):
        match = pattern.search(text)
        if not match:
            continue
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError:
            continue
    start = text.rfind("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            data = json.loads(text[start : end + 1])
            if isinstance(data, dict) and ("ok" in data or "created" in data):
                return data
        except json.JSONDecodeError:
            pass
    return None


def run_intel_sync_v3(conn: sqlite3.Connection | None = None) -> dict[str, Any]:
    """v3：仅 invoke skill；扫源/写库/API 全在 skill 内。"""
    dry = os.environ.get("INTEL_SYNC_DRY_RUN", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    instruction = "cron"
    if dry:
        instruction = "cron dry_run=true"
    timeout = _hermes_timeout()
    count_before = 0
    if conn is not None and not dry:
        count_before = conn.execute("SELECT COUNT(*) FROM intel_items").fetchone()[0]
    answer, _ = hermes_client.run_headless_skill(
        SKILL_INTEL_SYNC,
        instruction,
        timeout=timeout,
        prefer_stream=True,
        runtime_note="intel-sync-v3",
        context_suffix="intel-sync",
    )
    summary = _parse_v3_summary(answer or "")
    if summary:
        ok = bool(summary.get("ok", True))
        return {
            "mode": "skill-v3",
            "dry_run": dry,
            "ok": ok,
            "created": summary.get("created", 0),
            "updated": summary.get("updated", 0),
            "purged": summary.get("purged", 0),
            "rejected": summary.get("rejected", 0),
            "configured_sources": summary.get("configured_sources", 0),
            "notes": summary.get("notes", ""),
            "skill_attempts": summary.get("skill_attempts", 1),
        }
    created_delta = 0
    if conn is not None and not dry:
        count_after = conn.execute("SELECT COUNT(*) FROM intel_items").fetchone()[0]
        created_delta = max(0, count_after - count_before)
    if created_delta > 0:
        logger.warning(
            "intel-sync v3 unparseable summary but %s items written", created_delta
        )
        return {
            "mode": "skill-v3",
            "dry_run": dry,
            "ok": True,
            "created": created_delta,
            "updated": 0,
            "purged": 0,
            "notes": "skill 摘要 JSON 未解析，但 batch 已写入",
        }
    logger.warning("intel-sync v3 empty or unparseable response")
    return {
        "mode": "skill-v3",
        "dry_run": dry,
        "ok": False,
        "notes": "Hermes 未响应或无法解析 v3 摘要",
        "created": 0,
        "updated": 0,
        "purged": 0,
    }

