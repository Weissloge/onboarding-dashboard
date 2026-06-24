"""Generate knowledge item description + tags (Hermes skill or rules)."""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Optional

import hermes_client

logger = logging.getLogger("onboarding.knowledge_summarize")

JSON_RE = re.compile(r"\{[^{}]*\"description\"[^{}]*\}", re.DOTALL)


def _parse_json(text: str) -> Optional[dict[str, Any]]:
    if not text:
        return None
    text = text.strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict) and data.get("description"):
            return data
    except json.JSONDecodeError:
        pass
    m = JSON_RE.search(text)
    if m:
        try:
            data = json.loads(m.group(0))
            if isinstance(data, dict) and data.get("description"):
                return data
        except json.JSONDecodeError:
            pass
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            data = json.loads(text[start : end + 1])
            if isinstance(data, dict) and data.get("description"):
                return data
        except json.JSONDecodeError:
            pass
    return None


def _normalize_tags(raw: Any, source_type: str = "") -> list[str]:
    tags: list[str] = []
    if isinstance(raw, list):
        tags = [str(t).strip() for t in raw if str(t).strip()]
    elif isinstance(raw, str) and raw.strip():
        tags = [t.strip() for t in raw.split(",") if t.strip()]
    if source_type and source_type not in tags:
        tags.append(source_type)
    return tags[:8]


def summarize_rules(
    *,
    title: str,
    body: str = "",
    source_name: str = "",
    source_type: str = "",
) -> dict[str, Any]:
    desc = (body or "").strip()
    if not desc:
        desc = title.strip()
    desc = re.sub(r"https?://\S+", "", desc)
    desc = re.sub(r"\s+", " ", desc).strip()
    if len(desc) > 220:
        desc = desc[:217] + "…"
    tags = _normalize_tags([], source_type)
    if source_name:
        tags.insert(0, source_name[:20])
    return {"description": desc or title[:200], "tags": tags[:6]}


def summarize_via_hermes(
    *,
    title: str,
    body: str = "",
    url: str = "",
    source_name: str = "",
    source_type: str = "",
) -> Optional[dict[str, Any]]:
    if os.environ.get("HERMES_KB_DISABLED", "").strip().lower() in ("1", "true", "yes"):
        return None
    if os.environ.get("HERMES_CLASSIFY_DISABLED", "").strip().lower() in (
        "1",
        "true",
        "yes",
    ):
        return None

    payload = {
        "title": title,
        "url": url or "",
        "source_name": source_name or source_type or "未知",
        "source_type": source_type or "",
        "body": (body or title)[:2500],
    }
    instruction = "输入 JSON：\n" + json.dumps(payload, ensure_ascii=False) + "\n\n请按 SKILL 要求输出一行 JSON。"
    answer, _ = hermes_client.run_headless_skill(
        "onboarding-kb-summarize",
        instruction,
        timeout=120,
        context_suffix="summarize",
    )
    parsed = _parse_json(answer or "")
    if not parsed:
        return None
    desc = str(parsed.get("description") or "")[:280]
    tags = _normalize_tags(parsed.get("tags"), source_type)
    return {"description": desc, "tags": tags}


def enrich_item_text(
    *,
    title: str,
    body: str = "",
    url: str = "",
    source_name: str = "",
    source_type: str = "",
) -> dict[str, Any]:
    hermes = summarize_via_hermes(
        title=title,
        body=body,
        url=url,
        source_name=source_name,
        source_type=source_type,
    )
    if hermes:
        hermes["classifier"] = "hermes"
        return hermes
    rules = summarize_rules(
        title=title,
        body=body,
        source_name=source_name,
        source_type=source_type,
    )
    rules["classifier"] = "rules"
    return rules
