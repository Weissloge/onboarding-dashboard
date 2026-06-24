"""Summarize intel items (especially B站周报 link lists) via Hermes or rules."""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
from typing import Any, Optional

import hermes_client

logger = logging.getLogger("onboarding.intel.summarize")

LINK_RE = re.compile(r"https?://\S+", re.I)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_RE = re.compile(r"[a-zA-Z]")
BRACKET_LINE = re.compile(r"^\[(.+?)\]\s*(https?://\S+)\s*$")
PLAIN_LINE = re.compile(r"^(.+?)\s+(https?://\S+)\s*$")
TITLE_SEP_RE = re.compile(r"\s*[—–\-]\s*")
PUBLISH_DATE_PREFIX_RE = re.compile(r"^\d{4}年\d{1,2}月\d{1,2}日发布，\s*")

# Common Chinese mistranslations → canonical brand/product names.
BRAND_TERM_FIXES: tuple[tuple[str, str], ...] = (
    ("开放人工智能", "OpenAI"),
    ("Open AI", "OpenAI"),
    ("克洛德", "Claude"),
    ("克劳德", "Claude"),
    ("迷你麦", "MiniMax"),
    ("深度求索", "DeepSeek"),
    ("谷歌深度思维", "DeepMind"),
    ("智谱清言", "Zhipu"),
    ("月之暗面", "Moonshot"),
    ("通义千问", "Qwen"),
    ("字节跳动", "ByteDance"),
    ("火山引擎", "Volcengine"),
)

# Messy source_name values → short brand for title prefix.
SOURCE_NAME_BRAND: dict[str, str] = {
    "Claude / Anthropic 产品": "Anthropic",
    "Claude / Anthropic": "Anthropic",
}


def parse_desc_links(desc: str) -> list[tuple[str, str]]:
    items: list[tuple[str, str]] = []
    for line in (desc or "").strip().splitlines():
        line = line.strip()
        if not line:
            continue
        m = BRACKET_LINE.match(line)
        if m:
            items.append((m.group(1).strip(), m.group(2).strip()))
            continue
        m = PLAIN_LINE.match(line)
        if m and not m.group(1).startswith("http"):
            items.append((m.group(1).strip(), m.group(2).strip()))
            continue
        if line.startswith("http"):
            items.append(("—", line.strip()))
    return items


def is_link_dump(text: str) -> bool:
    if not text:
        return False
    return len(LINK_RE.findall(text)) >= 3


def is_mostly_english(text: str) -> bool:
    """True when text is predominantly Latin letters (needs 中文摘要)."""
    text = (text or "").strip()
    if not text:
        return False
    cjk = len(CJK_RE.findall(text))
    latin = len(LATIN_RE.findall(text))
    if latin < 24:
        return False
    total = cjk + latin
    if total == 0:
        return False
    return cjk / total < 0.2


def fix_brand_terms(text: str) -> str:
    """Replace translated brand names with canonical Latin/stylized forms."""
    out = (text or "").strip()
    if not out:
        return out
    for wrong, right in BRAND_TERM_FIXES:
        out = out.replace(wrong, right)
    return out


def brand_for_title(source_name: str) -> str:
    """Canonical brand prefix from intel source name."""
    name = (source_name or "").strip()
    if not name:
        return ""
    if name in SOURCE_NAME_BRAND:
        return SOURCE_NAME_BRAND[name]
    lower = name.lower()
    if "anthropic" in lower or name.startswith("Claude"):
        return "Anthropic"
    if "openai" in lower or "开放人工智能" in name:
        return "OpenAI"
    if "minimax" in lower or "迷你麦" in name:
        return "MiniMax"
    if "deepseek" in lower or "深度求索" in name:
        return "DeepSeek"
    if "elevenlabs" in lower:
        return "ElevenLabs"
    for sep in (" · ", " / "):
        if sep in name:
            left, right = name.split(sep, 1)
            left = left.strip()
            right = right.strip()
            if len(left) <= 28 and not any(x in right for x in ("产品", "周报", "指南")):
                return left
            if len(left) <= 28:
                return left
    return name


def _split_brand_title(title: str) -> tuple[str, str]:
    title = (title or "").strip()
    if not title:
        return "", ""
    parts = TITLE_SEP_RE.split(title, maxsplit=1)
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip()
    return "", title


def _is_brand_dash_title(title: str) -> bool:
    brand, summary = _split_brand_title(title)
    if not brand or not summary:
        return False
    return bool(CJK_RE.search(summary)) and len(summary) >= 4


def _summary_snippet(summary: str, *, max_len: int = 40) -> str:
    text = PUBLISH_DATE_PREFIX_RE.sub("", (summary or "").strip())
    if not text:
        return ""
    first = re.split(r"[。！？\n]", text)[0].strip()
    if len(first) > max_len:
        first = first[: max_len - 1].rstrip() + "…"
    return first


def normalize_intel_title(
    title: str,
    summary: str = "",
    source_name: str = "",
) -> str:
    """Ensure `{brand} - {中文总结}` with canonical untranslated brand names."""
    title = fix_brand_terms((title or "").strip())
    summary = fix_brand_terms((summary or "").strip())
    brand = brand_for_title(source_name)

    if title.endswith("论文发布"):
        return title[:120]

    existing_brand, summary_part = _split_brand_title(title)
    if existing_brand:
        canonical = brand_for_title(existing_brand) or fix_brand_terms(existing_brand)
        summary_part = fix_brand_terms(summary_part) or _summary_snippet(summary)
        if canonical and summary_part:
            return f"{canonical} - {summary_part}"[:120]
        return title[:120]

    summary_part = title or _summary_snippet(summary)
    if not summary_part:
        return title[:120]
    if brand:
        return f"{brand} - {summary_part}"[:120]
    return summary_part[:120]


def _clean_localized_title(title: str, summary: str, source_name: str = "") -> str:
    """Backward-compatible alias for title normalization."""
    return normalize_intel_title(title, summary, source_name)


def needs_chinese_summary(item: dict[str, Any]) -> bool:
    """Whether item summary/body/title should go through 中文摘要."""
    body = (item.get("body") or "").strip()
    summary = (item.get("summary") or "").strip()
    title = (item.get("title") or "").strip()
    combined = " ".join(x for x in (title, summary, body) if x)

    if is_link_dump(body) or is_link_dump(summary):
        return True
    if not summary and bool(body):
        return True
    if _is_brand_dash_title(title):
        combined_body = " ".join(x for x in (summary, body) if x)
        if combined_body and is_mostly_english(combined_body):
            return True
        return False
    # 标题英文开头 + 中文后缀（如 "Introducing Claude Corps — 中文…"）
    if title and re.match(r"^[A-Za-z]", title) and re.search(r"[\u4e00-\u9fff]", title):
        if len(LATIN_RE.findall(title.split("—")[0].split("-")[0])) > 8:
            return True
    if is_mostly_english(title):
        return True
    if is_mostly_english(combined):
        return True
    return False


def fallback_summarize(title: str, raw_body: str, source_name: str = "") -> dict[str, str]:
    """Rule-based summary when Hermes unavailable."""
    links = parse_desc_links(raw_body)
    if not links:
        plain = (raw_body or "").strip().replace("\n", " ")
        if is_mostly_english(plain) or is_mostly_english(title):
            src = (source_name or "外部源").strip()
            return {
                "title": f"【待摘要】{(title or src)[:50]}",
                "summary": f"来自{src}的更新；中文摘要生成中，请稍后点击「同步资讯」重试。",
                "body": "• **说明**：原文为英文，系统将自动重新生成中文摘要",
            }
        if len(plain) > 280:
            plain = plain[:277] + "…"
        return {"summary": plain or title, "body": raw_body or ""}

    names = [n for n, _ in links if n and n != "—"]
    head = names[:8]
    summary = f"本期 {len(links)} 条："
    summary += "、".join(head)
    if len(names) > len(head):
        summary += f" 等 {len(names)} 项"
    if len(summary) > 280:
        summary = summary[:277] + "…"

    bullets: list[str] = []
    for name, url in links[:20]:
        label = name if name != "—" else url.split("/")[2] if "/" in url else url
        bullets.append(f"• **{label}**")
    body = "\n".join(bullets)
    if len(links) > 20:
        body += f"\n\n… 另有 {len(links) - 20} 条，见 B 站视频简介"
    body += "\n\n（链接见原文）"
    return {"summary": summary, "body": body}


_CLARIFY_MARKERS = ("无人值守", "后台工作流", "不要中途停下", "不必等待人工")


def _parse_summary_json(text: str) -> Optional[dict[str, str]]:
    if not text:
        return None
    text = text.strip()
    if any(m in text for m in _CLARIFY_MARKERS):
        return None
    try:
        data = json.loads(text)
        if isinstance(data, dict) and data.get("summary"):
            out = {
                "summary": str(data["summary"])[:280],
                "body": str(data.get("body") or data["summary"]),
            }
            if data.get("title"):
                out["title"] = str(data["title"])[:120]
            return out
    except json.JSONDecodeError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            data = json.loads(text[start : end + 1])
            if isinstance(data, dict) and data.get("summary"):
                out = {
                    "summary": str(data["summary"])[:280],
                    "body": str(data.get("body") or data["summary"]),
                }
                if data.get("title"):
                    out["title"] = str(data["title"])[:120]
                return out
        except json.JSONDecodeError:
            pass
    return None


def summarize_via_hermes(
    *,
    title: str,
    raw_body: str,
    source_name: str = "",
    published_at: str = "",
    user_focus: Optional[list[str]] = None,
) -> Optional[dict[str, str]]:
    if os.environ.get("HERMES_INTEL_DISABLED", "").strip().lower() in (
        "1",
        "true",
        "yes",
    ):
        return None

    links = parse_desc_links(raw_body)
    link_preview = "\n".join(f"- {n}: {u}" for n, u in links[:25])
    if len(links) > 25:
        link_preview += f"\n… 共 {len(links)} 条"

    import intel_user_focus

    focus = user_focus or intel_user_focus.default_user_focus()
    raw = (raw_body or "").strip()
    is_article = not parse_desc_links(raw) and len(raw) > 40
    payload = {
        "title": title,
        "source_name": source_name,
        "published_at": (published_at or "").strip(),
        "user_focus": focus,
        "raw_body": (raw[:3500] if is_article else link_preview or raw[:2000]),
        "mostly_english": is_mostly_english(raw or title),
    }
    instruction = (
        "输入 JSON：\n"
        + json.dumps(payload, ensure_ascii=False)
        + "\n\n请按 SKILL 要求输出一行 JSON。"
        + "【硬性要求】title 格式 `{source_name} - {中文总结}`，品牌名勿翻译（OpenAI/MiniMax/Claude 等）；"
        "summary、body 必须简体中文；"
        "即使 raw_body 为英文 RSS/Abstract，也须用中文概括，禁止输出英文句子。"
        + "summary 必须以 YYYY年M月D日发布， 开头（与 published_at 一致）；"
        "body 首条为 • **发布时间**：YYYY年M月D日；"
        "summary 须写清主语，完整陈述句，以句号收束；"
        "arXiv 类标题以「论文发布」结尾，勿写成产品上线。"
        "勿用空格堆砌短语或标题复读。"
    )
    try:
        answer, _ = hermes_client.run_headless_skill(
            "onboarding-intel-summarize",
            instruction,
            timeout=180,
            prefer_stream=True,
            runtime_note="intel resummarize",
            context_suffix="summarize",
        )
        return _parse_summary_json(answer)
    except Exception as e:
        logger.warning("hermes summarize failed: %s", e)
        return None


def enrich_item_text(
    item: dict[str, Any],
    *,
    user_focus: Optional[list[str]] = None,
    force: bool = False,
) -> dict[str, Any]:
    """Ensure summary/body/title are readable 中文, not raw link dumps or English RSS."""
    body = (item.get("body") or "").strip()
    summary = (item.get("summary") or "").strip()
    title = (item.get("title") or "").strip()

    if not force and not needs_chinese_summary(item):
        return item

    hermes = summarize_via_hermes(
        title=title,
        raw_body=body or summary,
        source_name=(item.get("source_name") or ""),
        published_at=(item.get("published_at") or item.get("fetched_at") or ""),
        user_focus=user_focus,
    )
    if not hermes:
        hermes = fallback_summarize(title, body or summary, item.get("source_name") or "")

    out = dict(item)
    src = (item.get("source_name") or "").strip()
    new_title = normalize_intel_title(
        hermes.get("title") or title,
        hermes.get("summary") or summary,
        src,
    )
    out["title"] = new_title
    out["summary"] = fix_brand_terms(hermes.get("summary") or summary)
    out["body"] = hermes.get("body") or body
    out["title"] = normalize_intel_title(
        out.get("title") or title,
        out.get("summary") or "",
        src,
    )
    return out


def resummarize_non_chinese_items(conn: sqlite3.Connection) -> dict[str, int]:
    """Fix items still showing English summary/body."""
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
        title_clean = normalize_intel_title(
            item.get("title") or "",
            item.get("summary") or "",
            item.get("source_name") or "",
        )
        if not needs_chinese_summary(item):
            if title_clean == (item.get("title") or ""):
                continue
            conn.execute(
                "UPDATE intel_items SET title=?, updated_at=datetime('now') WHERE id=?",
                (title_clean, item["id"]),
            )
            updated += 1
            continue
        enriched = enrich_item_text(item)
        enriched["title"] = normalize_intel_title(
            enriched.get("title") or "",
            enriched.get("summary") or "",
            item.get("source_name") or "",
        )
        if (
            enriched.get("summary") == item.get("summary")
            and enriched.get("body") == item.get("body")
            and enriched.get("title") == item.get("title")
        ):
            continue
        conn.execute(
            "UPDATE intel_items SET title=?, summary=?, body=?, updated_at=datetime('now') WHERE id=?",
            (
                enriched.get("title") or item.get("title") or "",
                enriched.get("summary") or "",
                enriched.get("body") or "",
                item["id"],
            ),
        )
        updated += 1
    conn.commit()
    return {"updated": updated}


def resummarize_unread_items(
    conn: sqlite3.Connection,
    *,
    dry_run: bool = False,
) -> dict[str, int]:
    """Re-run Hermes 中文摘要 for all unread items still in list window."""
    import intel_enrich
    import intel_retention
    import intel_user_focus

    conn.row_factory = sqlite3.Row
    clause, params = intel_retention.retention_sql_clause()
    rows = conn.execute(
        "SELECT * FROM intel_items WHERE read_status='unread'" + clause,
        params,
    ).fetchall()
    focus = intel_user_focus.default_user_focus()
    domain_index = intel_enrich._domain_index(conn)
    updated = 0
    skipped = 0
    errors = 0
    total = len(rows)
    for idx, row in enumerate(rows, start=1):
        item = intel_enrich.enrich_item_metadata(conn, dict(row), domain_index=domain_index)
        print(
            json.dumps(
                {
                    "step": idx,
                    "total": total,
                    "id": item.get("id"),
                    "title": (item.get("title") or "")[:60],
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        if dry_run:
            continue
        try:
            enriched = enrich_item_text(item, user_focus=focus, force=True)
        except Exception as e:
            logger.warning("resummarize unread %s failed: %s", item.get("id"), e)
            errors += 1
            continue
        new_title = enriched.get("title") or item.get("title") or ""
        new_summary = enriched.get("summary") or item.get("summary") or ""
        new_body = enriched.get("body") or item.get("body") or ""
        src = (enriched.get("source_name") or item.get("source_name") or "").strip()
        if (
            new_summary == (item.get("summary") or "")
            and new_body == (item.get("body") or "")
            and new_title == (item.get("title") or "")
        ):
            skipped += 1
            continue
        conn.execute(
            """
            UPDATE intel_items
            SET title=?, summary=?, body=?, source_name=?, updated_at=datetime('now')
            WHERE id=?
            """,
            (new_title, new_summary, new_body, src, item["id"]),
        )
        conn.commit()
        updated += 1
    conn.commit()
    purge_stats: dict[str, int] = {}
    if not dry_run:
        try:
            purge_stats = hermes_client.purge_ephemeral_onboarding_sessions(
                skill_contains="summarize",
            )
        except Exception as e:
            logger.warning("purge ephemeral summarize sessions failed: %s", e)
    return {
        "total": len(rows),
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
        "dry_run": int(dry_run),
        **purge_stats,
    }
