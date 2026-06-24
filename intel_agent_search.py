"""Path A — parallel Hermes official-source search (intel-official-search skill)."""
from __future__ import annotations

import logging
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Optional

import intel_hermes
import intel_retention

logger = logging.getLogger("onboarding.intel.agent_search")

SKILL_WORKER = (
    Path(__file__).resolve().parent
    / "skills"
    / "intel-official-search"
    / "search-one-source"
    / "SKILL.md"
)

# No public RSS — Path A targets (search_queries seeded in catalog)
OFFICIAL_SEARCH_TARGETS: list[dict[str, Any]] = [
    {
        "id": "src-anthropic",
        "name": "Anthropic",
        "homepage": "https://www.anthropic.com/news",
        "domains": ["anthropic.com"],
        "priority": 1,
        "search_queries": [
            "Anthropic Claude news announcement site:anthropic.com",
            "Anthropic model release last 3 days",
        ],
    },
    {
        "id": "src-claude",
        "name": "Claude / Anthropic 产品",
        "homepage": "https://claude.com/blog",
        "domains": ["claude.com", "code.claude.com"],
        "priority": 2,
        "search_queries": [
            "Claude blog Agent announcement site:claude.com",
            "Claude Code update last 3 days",
        ],
    },
    {
        "id": "src-mistral",
        "name": "Mistral AI",
        "homepage": "https://mistral.ai/news",
        "domains": ["mistral.ai"],
        "priority": 2,
        "search_queries": [
            "Mistral AI model announcement site:mistral.ai",
            "Mistral release last 3 days",
        ],
    },
    {
        "id": "src-meta-ai",
        "name": "Meta AI",
        "homepage": "https://ai.meta.com/blog/",
        "domains": ["ai.meta.com", "meta.com"],
        "priority": 2,
        "search_queries": [
            "Meta AI Llama release site:ai.meta.com",
            "Llama model announcement last week",
        ],
    },
    {
        "id": "src-xai",
        "name": "xAI",
        "homepage": "https://x.ai/news",
        "domains": ["x.ai"],
        "priority": 2,
        "search_queries": [
            "xAI Grok announcement site:x.ai",
            "Grok API model update last 3 days",
        ],
    },
    {
        "id": "src-deepseek",
        "name": "DeepSeek",
        "homepage": "https://api-docs.deepseek.com/news",
        "domains": ["api-docs.deepseek.com"],
        "priority": 2,
        "search_queries": [
            "site:api-docs.deepseek.com/news DeepSeek 模型 发布",
            "DeepSeek R1 V3 site:api-docs.deepseek.com/news",
        ],
    },
    {
        "id": "src-qwen",
        "name": "Qwen / 通义 / ModelScope",
        "homepage": "https://qwen.ai/blog",
        "domains": ["qwen.ai", "qwenlm.github.io", "modelscope.cn", "tongyi.aliyun.com", "chat.qwen.ai"],
        "priority": 2,
        "search_queries": [
            "site:qwen.ai/blog Qwen 模型 发布",
            "site:qwenlm.github.io/blog Qwen 发布",
            "site:modelscope.cn/models Qwen 新模型",
        ],
    },
    {
        "id": "src-zhipu",
        "name": "智谱 AI",
        "homepage": "https://z.ai/blog",
        "domains": ["z.ai", "docs.z.ai"],
        "priority": 2,
        "search_queries": [
            "site:z.ai/blog GLM 发布",
            "site:docs.z.ai/guides GLM 模型",
        ],
    },
    {
        "id": "src-hunyuan",
        "name": "腾讯混元",
        "homepage": "https://llm.hunyuan.tencent.com",
        "domains": [
            "llm.hunyuan.tencent.com",
            "hunyuan.tencent.com",
            "yuanbao.tencent.com",
            "hunyuan-image.com",
            "hunyuanocr.org",
            "3d.hunyuan.tencent.com",
        ],
        "priority": 2,
        "search_queries": [
            "site:llm.hunyuan.tencent.com 混元 发布",
            "site:hunyuan.tencent.com 混元 模型",
        ],
    },
    {
        "id": "src-kimi",
        "name": "月之暗面 Kimi",
        "homepage": "https://www.kimi.com/blog",
        "domains": ["kimi.com", "kimi.moonshot.cn"],
        "priority": 2,
        "search_queries": [
            "site:kimi.com/blog Kimi 模型 发布",
            "site:kimi.com/products OR site:kimi.com/features Kimi",
        ],
    },
    {
        "id": "src-minimax",
        "name": "MiniMax",
        "homepage": "https://www.minimax.io/news",
        "domains": ["minimax.io", "minimaxi.com", "agent.minimax.io", "hailuoai.video", "api.minimax.chat"],
        "priority": 2,
        "search_queries": [
            "site:minimax.io/news MiniMax 发布",
            "site:minimaxi.com/news MiniMax 模型",
        ],
    },
    {
        "id": "src-baichuan",
        "name": "百川智能",
        "homepage": "https://platform.baichuan-ai.com",
        "domains": ["platform.baichuan-ai.com", "npc.baichuan-ai.com", "ying.baichuan-ai.com", "baichuan-ai.com"],
        "priority": 2,
        "search_queries": [
            "site:platform.baichuan-ai.com OR site:baichuan-ai.com 百川 发布",
        ],
    },
    {
        "id": "src-bytedance-seed",
        "name": "ByteDance Seed / 火山",
        "homepage": "https://seed.bytedance.com/zh/blog",
        "domains": ["seed.bytedance.com", "volcengine.com", "promptpilot.volcengine.com"],
        "priority": 2,
        "search_queries": [
            "site:seed.bytedance.com Seed 模型 发布",
            "site:volcengine.com/docs 豆包 大模型",
        ],
    },
    {
        "id": "src-tiangong",
        "name": "天工 AI",
        "homepage": "https://model-platform.tiangong.cn",
        "domains": ["model-platform.tiangong.cn"],
        "priority": 3,
        "search_queries": [
            "site:model-platform.tiangong.cn 天工 大模型",
        ],
    },
    {
        "id": "src-kling",
        "name": "快手可灵",
        "homepage": "https://app.klingai.com/cn",
        "domains": ["app.klingai.com", "klingai.com"],
        "priority": 3,
        "search_queries": [
            "site:app.klingai.com 可灵 Kling 发布",
        ],
    },
    {
        "id": "src-vidu",
        "name": "生数科技 Vidu",
        "homepage": "https://www.vidu.com/zh/create",
        "domains": ["vidu.com", "vidu.studio"],
        "priority": 3,
        "search_queries": [
            "site:vidu.com Vidu 视频 发布",
        ],
    },
]

# 公司 tier — Path A 并行补扫（search_queries 以 catalog 为准，此处为 fallback）
COMPANY_SEARCH_TARGETS: list[dict[str, Any]] = [
    {
        "id": "src-ycloud",
        "name": "YCloud",
        "homepage": "https://www.ycloud.com/",
        "domains": ["ycloud.com", "helpdocs.ycloud.com", "docs.ycloud.com"],
        "tier": "company",
        "priority": 1,
        "search_queries": [
            "site:helpdocs.ycloud.com YCloud 更新 OR changelog",
            "site:docs.ycloud.com/reference/changelog YCloud API",
            "site:ycloud.com/id YCloud Indonesia WhatsApp",
        ],
    },
    {
        "id": "src-qipeng",
        "name": "浙江企朋网络",
        "homepage": "https://www.qipeng.com/",
        "domains": ["qipeng.com"],
        "tier": "company",
        "priority": 2,
        "search_queries": [
            "site:qipeng.com 企朋 新闻 OR 产品",
            "企朋网络 YCloud 动态",
        ],
    },
    {
        "id": "src-yunpian",
        "name": "云片 Yunpian",
        "homepage": "https://www.yunpian.com/",
        "domains": ["yunpian.com"],
        "tier": "company",
        "priority": 2,
        "search_queries": [
            "site:yunpian.com 云片 产品 更新",
            "云片 国际短信 出海 数据出境",
        ],
    },
    {
        "id": "src-simboss",
        "name": "SIMBOSS",
        "homepage": "https://www.simboss.com/",
        "domains": ["simboss.com"],
        "tier": "company",
        "priority": 2,
        "search_queries": [
            "site:simboss.com SIMBOSS 物联网 产品",
            "site:simboss.com 国际物联网卡 出海",
        ],
    },
    {
        "id": "src-qipeng-group-media",
        "name": "企朋/YCloud 行业报道",
        "homepage": "",
        "domains": ["36kr.com", "jiqizhixin.com", "huxiu.com", "sohu.com", "ithome.com"],
        "tier": "company",
        "priority": 2,
        "search_queries": [
            "YCloud OR 企朋 OR 云片 WhatsApp BSP 融资 产品",
            "YCloud Indonesia OR 印尼 WhatsApp 出海",
        ],
    },
    {
        "id": "src-qipeng-overseas",
        "name": "企朋/YCloud 海外业务",
        "homepage": "https://www.ycloud.com/id/about-us",
        "domains": [
            "ycloud.com",
            "yunpian.com",
            "simboss.com",
            "techinasia.com",
            "jakartapost.com",
            "accesswire.com",
            "linkedin.com",
        ],
        "tier": "company",
        "priority": 1,
        "search_queries": [
            "YCloud WhatsApp Indonesia Jakarta partner OR hiring",
            "YCloud International Southeast Asia WhatsApp BSP expansion",
            "企朋 OR 云片 OR SIMBOSS 出海 印尼 OR 东南亚",
        ],
    },
]

_AGENT_SEARCH_TARGETS: list[dict[str, Any]] = (
    OFFICIAL_SEARCH_TARGETS + COMPANY_SEARCH_TARGETS
)

def _parallelism() -> int:
    try:
        return max(1, min(8, int(os.environ.get("INTEL_AGENT_PARALLEL", "4"))))
    except ValueError:
        return 4


def _source_timeout() -> int:
    try:
        return max(60, int(os.environ.get("INTEL_AGENT_SOURCE_TIMEOUT", "300")))
    except ValueError:
        return 300


def _fetch_policy() -> dict[str, Any]:
    """Passthrough config for skill-side waterfall (logic lives in SKILL.md)."""
    try:
        max_search = max(1, min(4, int(os.environ.get("INTEL_FETCH_MAX_SEARCH", "2"))))
    except ValueError:
        max_search = 2
    try:
        max_extract = max(1, min(6, int(os.environ.get("INTEL_FETCH_MAX_EXTRACT", "3"))))
    except ValueError:
        max_extract = 3
    policy: dict[str, Any] = {
        "max_search": max_search,
        "max_extract_urls": max_extract,
        "waterfall": ["web_search", "web_extract", "browser"],
    }
    cdp = (os.environ.get("INTEL_BROWSER_CDP_URL") or "").strip()
    if cdp:
        policy["browser_cdp_url"] = cdp
    return policy


def _build_fetch_urls(source: dict[str, Any]) -> list[str]:
    """URLs for web_extract / browser fallback (homepage + publication_paths)."""
    cfg_paths = source.get("publication_paths") or []
    explicit = source.get("fetch_urls") or []
    homepage = (source.get("homepage") or "").strip().rstrip("/")
    out: list[str] = []
    seen: set[str] = set()

    def add(url: str) -> None:
        u = (url or "").strip()
        if not u or u in seen:
            return
        seen.add(u)
        out.append(u)

    for u in explicit:
        add(u)
    add(homepage)
    for path in cfg_paths:
        p = (path or "").strip()
        if not p:
            continue
        if p.startswith("http://") or p.startswith("https://"):
            add(p)
        elif homepage and p.startswith("/"):
            add(homepage + p)
        elif homepage:
            add(f"{homepage}/{p.lstrip('/')}")

    domains = source.get("domains") or []
    for domain in domains:
        d = (domain or "").strip()
        if d == "helpdocs.ycloud.com":
            add(f"https://{d}/help-center/update-log.md")
        elif d == "docs.ycloud.com":
            add(f"https://{d}/reference/changelog")

    return out[:5]


def _merge_source_config(db_source: dict[str, Any]) -> dict[str, Any]:
    """Overlay catalog DB row with built-in search_queries."""
    sid = db_source.get("id") or ""
    template = next((t for t in _AGENT_SEARCH_TARGETS if t["id"] == sid), None)
    cfg = db_source.get("config") or {}
    tier = db_source.get("tier") or (template or {}).get("tier") or "work"
    default_query = (
        f"{db_source.get('name', sid)} 产品 发布 更新 last 7 days"
        if tier == "company"
        else f"{db_source.get('name', sid)} AI announcement last 3 days"
    )
    out = {
        "id": sid,
        "name": db_source.get("name") or (template or {}).get("name", sid),
        "homepage": cfg.get("homepage") or (template or {}).get("homepage", ""),
        "domains": cfg.get("domains") or (template or {}).get("domains", []),
        "publication_paths": cfg.get("publication_paths") or (template or {}).get("publication_paths") or [],
        "tier": tier,
        "priority": int(cfg.get("priority") or (template or {}).get("priority") or 3),
        "search_queries": cfg.get("search_queries")
        or (template or {}).get("search_queries")
        or [default_query],
    }
    out["fetch_urls"] = _build_fetch_urls(out)
    return out


def _run_worker(payload: dict[str, Any], *, label: str) -> Optional[dict[str, Any]]:
    """One Hermes session per source — fetch waterfall runs entirely in skill."""
    old_timeout = os.environ.get("INTEL_HERMES_TIMEOUT")
    os.environ["INTEL_HERMES_TIMEOUT"] = str(_source_timeout())
    try:
        return intel_hermes._run_hermes_skill(
            "onboarding-intel-official-search-one",
            payload,
            label=label,
            runtime_note=(
                "Path A worker：三级瀑布 web_search→web_extract→browser 全部在 skill 内顺序执行；"
                "按 payload.fetch_policy 连接 CDP；禁止跳过档2/档3。"
                "输出 items：title 为 `{source_name} - {中文总结}`（品牌勿译 OpenAI/MiniMax/Claude 等），summary/body 简体中文。"
            ),
        )
    finally:
        if old_timeout is None:
            os.environ.pop("INTEL_HERMES_TIMEOUT", None)
        else:
            os.environ["INTEL_HERMES_TIMEOUT"] = old_timeout


def _search_one_source(
    source: dict[str, Any],
    *,
    user_focus: list[str],
    existing_ids: list[str],
    retention_days: int,
) -> dict[str, Any]:
    source_id = source.get("id") or "unknown"
    payload = {
        "source": source,
        "fetch_policy": _fetch_policy(),
        "user_focus": user_focus,
        "retention_days": retention_days,
        "existing_external_ids": existing_ids,
    }
    label = f"search-{source_id}"
    try:
        out = _run_worker(payload, label=label)
    except Exception as e:
        logger.warning("worker %s error: %s", source_id, e)
        return {"source_id": source_id, "items": [], "error": str(e), "ok": False}

    if not out:
        return {"source_id": source_id, "items": [], "ok": False, "notes": "timeout or parse fail"}

    tier = source.get("tier") or "work"
    for item in out.get("items") or []:
        if isinstance(item, dict):
            item.setdefault("tier", tier)
            if tier == "company":
                item.setdefault("is_focus", True)

    items = out.get("items") if isinstance(out.get("items"), list) else []
    fetch_tried = out.get("fetch_tried")
    return {
        "source_id": source_id,
        "items": items,
        "searched": out.get("searched", 0),
        "fetch_tried": fetch_tried if isinstance(fetch_tried, list) else [],
        "notes": out.get("notes", ""),
        "ok": True,
    }


def _dedupe_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for item in sorted(items, key=lambda x: int(x.get("_priority") or 99)):
        ext = (item.get("external_id") or "").strip()
        if not ext or ext in seen:
            continue
        seen.add(ext)
        item.pop("_priority", None)
        out.append(item)
    return out[:8]


def run_parallel_official_search(
    conn: sqlite3.Connection,
    *,
    user_focus: Optional[list[str]] = None,
    sources: Optional[list[dict[str, Any]]] = None,
    existing_external_ids: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Parallel Path A — one Hermes worker per source."""
    if not intel_hermes._agent_search_enabled():
        return {"ok": False, "skipped": True, "notes": "INTEL_AGENT_SEARCH disabled"}

    import intel_user_focus

    focus = user_focus or intel_user_focus.default_user_focus()
    retention_days = intel_retention.retention_days()

    if sources is None:
        ctx = intel_hermes._load_context(conn)
        id_set = {t["id"] for t in _AGENT_SEARCH_TARGETS}
        sources = [
            _merge_source_config(s)
            for s in ctx["sources"]
            if s.get("id") in id_set
        ]
    else:
        sources = [_merge_source_config(s) for s in sources]

    if not sources:
        return {"ok": True, "selected": 0, "notes": "无 Path A 源", "workers": 0}

    existing = list(existing_external_ids or [])
    if not existing:
        ctx = intel_hermes._load_context(conn)
        existing = ctx["existing_external_ids"]

    parallelism = _parallelism()
    worker_results: list[dict[str, Any]] = []
    all_items: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=parallelism) as pool:
        futures = {
            pool.submit(
                _search_one_source,
                src,
                user_focus=focus,
                existing_ids=existing,
                retention_days=retention_days,
            ): src
            for src in sources
        }
        for fut in as_completed(futures):
            src = futures[fut]
            try:
                result = fut.result()
            except Exception as e:
                result = {
                    "source_id": src.get("id"),
                    "items": [],
                    "ok": False,
                    "error": str(e),
                }
            worker_results.append(result)
            ft = result.get("fetch_tried") or []
            if ft:
                logger.info("worker %s fetch_tried=%s", result.get("source_id"), ft)
            for item in result.get("items") or []:
                if isinstance(item, dict):
                    item["_priority"] = src.get("priority") or 3
                    all_items.append(item)

    merged = _dedupe_items(all_items)
    stats = intel_hermes.import_agent_items(conn, merged, user_focus=focus, enrich=True)

    ok_workers = sum(1 for w in worker_results if w.get("ok"))
    notes_parts = [
        w.get("notes")
        for w in worker_results
        if w.get("notes") and w.get("items")
    ]
    empty_notes = [
        f"{w.get('source_id')}:无"
        for w in worker_results
        if w.get("ok") and not (w.get("items") or [])
    ]
    summary_note = f"{len(sources)}源×{parallelism}并行，{ok_workers}成功"
    if notes_parts:
        summary_note += "；" + "；".join(notes_parts[:3])
    elif empty_notes:
        summary_note += "；近3天" + ",".join(empty_notes[:4])

    return {
        "ok": ok_workers > 0 or bool(merged),
        "parallelism": parallelism,
        "workers": len(sources),
        "workers_ok": ok_workers,
        "selected": len(merged),
        "worker_details": [
            {
                "source_id": w.get("source_id"),
                "items": len(w.get("items") or []),
                "ok": w.get("ok"),
                "fetch_tried": w.get("fetch_tried") or [],
                "notes": (w.get("notes") or w.get("error") or "")[:80],
            }
            for w in worker_results
        ],
        "notes": summary_note,
        **stats,
    }
