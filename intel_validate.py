"""Pre-write validation for intel items from Hermes skill output."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

import intel_summarize

LINK_RE = re.compile(r"https?://", re.I)
PUBLISH_DATE_PREFIX_RE = re.compile(r"^\d{4}年\d{1,2}月\d{1,2}日发布，")
VALID_TIERS = frozenset({"work", "company", "life"})
VALID_SOURCE_TYPES = frozenset(
    {
        "oa",
        "official_site",
        "wechat_mp",
        "rss",
        "web_search",
        "comm_promote",
        "manual",
        "bilibili",
    }
)


def validate_intel_item(item: dict[str, Any]) -> tuple[bool, str]:
    """Return (ok, reason). Used as a gate before SQLite upsert."""
    if not isinstance(item, dict):
        return False, "not a dict"

    def _text(field: str) -> str:
        val = item.get(field)
        if isinstance(val, list):
            val = "\n".join(str(x).strip() for x in val if str(x).strip())
        elif val is None:
            val = ""
        else:
            val = str(val)
        return val.strip()

    ext = _text("external_id")
    if not ext or len(ext) > 200:
        return False, "invalid external_id"

    title = _text("title")
    if len(title) < 4:
        return False, "title too short"
    if len(title) > 300:
        return False, "title too long"

    summary = _text("summary")
    if len(summary) < 8:
        return False, "summary too short"
    if len(summary) > 500:
        return False, "summary too long"

    tier = (item.get("tier") or "work").strip()
    if tier not in VALID_TIERS:
        return False, f"bad tier: {tier}"

    st = (item.get("source_type") or "manual").strip()
    if st not in VALID_SOURCE_TYPES:
        return False, f"bad source_type: {st}"

    source_name = _text("source_name")
    if len(source_name) < 2:
        return False, "missing source_name"

    url = _text("source_url")
    if url:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return False, "invalid source_url"

    published_at = _text("published_at")
    if len(published_at) < 8:
        return False, "missing published_at"

    body = _text("body")
    if body and len(LINK_RE.findall(body)) > 2:
        return False, "body contains raw URLs"

    if intel_summarize.is_link_dump(summary) or intel_summarize.is_link_dump(body):
        return False, "link dump"

    import intel_enrich

    weak, weak_reason = intel_enrich.is_weak_summary(summary, title)
    if weak:
        return False, weak_reason

    if not PUBLISH_DATE_PREFIX_RE.match(summary):
        return False, "summary missing publish date prefix"

    ext_l = ext.lower()
    url_l = url.lower()
    if ext_l.startswith("rss:src-arxiv-survey:") or "arxiv.org" in url_l:
        if not title.endswith("论文发布"):
            return False, "arxiv title must end with 论文发布"
        if any(x in title for x in ("预览版发布", "正式上线", "官宣", "上线")):
            return False, "arxiv title looks like product launch"

    if intel_summarize.needs_chinese_summary(item):
        return False, "not readable chinese"

    return True, ""


def partition_items(
    items: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    ok: list[dict[str, Any]] = []
    bad: list[dict[str, str]] = []
    for raw in items:
        if not isinstance(raw, dict):
            bad.append({"external_id": "", "reason": "not a dict"})
            continue
        passed, reason = validate_intel_item(raw)
        ext = (raw.get("external_id") or "").strip()
        if passed:
            ok.append(raw)
        else:
            bad.append({"external_id": ext, "reason": reason})
    return ok, bad
