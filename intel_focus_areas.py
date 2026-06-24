"""资讯关注领域 ↔ 信息源 映射 — 增补源时在此维护 focus_area 归属。

技术配置（homepage、search_queries）在 intel_sources_catalog.py；
本文件回答：「有哪些领域？每个领域扫哪些源？」

生成可读清单：python3 scripts/intel_sources_registry.py --write
"""
from __future__ import annotations

from typing import Any

FOCUS_AREA_META: dict[str, dict[str, str]] = {
    "llm-aggregator": {
        "label": "大模型 · 周报聚合",
        "description": "B 站 AI 大模型周报；每期 10~30 条已筛选外链，152 期域名统计基线",
    },
    "llm-global": {
        "label": "大模型 · 海外前沿",
        "description": "OpenAI、Anthropic、Google、Meta 等 frontier 模型与 Agent",
    },
    "llm-china": {
        "label": "大模型 · 国内厂商",
        "description": "Qwen、智谱、混元、Kimi、MiniMax、DeepSeek、Seed 等国内发布页",
    },
    "voice-ai": {
        "label": "语音 AI",
        "description": "TTS、ASR、端到端 Realtime 语音；ElevenLabs、CosyVoice、豆包语音等",
    },
    "ai-outbound": {
        "label": "AI 外呼",
        "description": "国内（一知、百应）与海外原生（Bland、Retell、Vapi、PolyAI）",
    },
    "cpaas": {
        "label": "海外 CPaaS · 语音线路/短信",
        "description": "Twilio、Sinch、Infobip 等国际语音与 A2P 通道",
    },
    "qipeng-ecosystem": {
        "label": "企朋生态",
        "description": "YCloud、云片、SIMBOSS、集团及第三方/出海报道",
    },
    "regional-indonesia": {
        "label": "印尼 · AI 落地",
        "description": "限定域名媒体 + YCloud 印尼页；大模型/AI 产品落地",
    },
    "regional-mexico": {
        "label": "墨西哥 · AI 落地",
        "description": "限定域名媒体；墨西哥/拉美 AI 落地",
    },
    "research": {
        "label": "研究 · 趋势",
        "description": "arXiv 经策展、Stanford HAI 等（噪声较高）",
    },
    "startup-vc": {
        "label": "创业 · 播客",
        "description": "VC / 创业者访谈类播客（小宇宙等）",
    },
}

SOURCE_FOCUS_AREAS: dict[str, list[str]] = {
    "src-bili-ai-weekly": ["llm-aggregator"],
    "src-xyz-wuyuan": ["llm-global", "startup-vc"],
    "src-openai": ["llm-global", "voice-ai"],
    "src-anthropic": ["llm-global"],
    "src-google-ai": ["llm-global", "voice-ai"],
    "src-meta-ai": ["llm-global"],
    "src-mistral": ["llm-global"],
    "src-xai": ["llm-global", "voice-ai"],
    "src-claude": ["llm-global"],
    "src-huggingface": ["llm-global"],
    "src-nvidia-ai": ["llm-global"],
    "src-thinking-machines": ["llm-global"],
    "src-nous": ["llm-global"],
    "src-qwen": ["llm-china", "voice-ai"],
    "src-zhipu": ["llm-china"],
    "src-hunyuan": ["llm-china"],
    "src-kimi": ["llm-china"],
    "src-minimax": ["llm-china", "voice-ai"],
    "src-baichuan": ["llm-china"],
    "src-tiangong": ["llm-china"],
    "src-bytedance-seed": ["llm-china", "voice-ai"],
    "src-deepseek": ["llm-china"],
    "src-kling": ["llm-china"],
    "src-vidu": ["llm-china"],
    "src-elevenlabs": ["voice-ai"],
    "src-funaudio-cosyvoice": ["voice-ai"],
    "src-doubao-voice": ["voice-ai"],
    "src-fish-audio": ["voice-ai"],
    "src-deepgram": ["voice-ai"],
    "src-inworld": ["voice-ai"],
    "src-yiwise": ["ai-outbound"],
    "src-byai": ["ai-outbound"],
    "src-bland-ai": ["ai-outbound"],
    "src-retell-ai": ["ai-outbound"],
    "src-vapi-ai": ["ai-outbound"],
    "src-poly-ai": ["ai-outbound"],
    "src-twilio": ["cpaas"],
    "src-sinch": ["cpaas"],
    "src-infobip": ["cpaas"],
    "src-indonesia-ai-media": ["regional-indonesia"],
    "src-mexico-ai-media": ["regional-mexico"],
    "src-arxiv-survey": ["research"],
    "src-stanford-hai": ["research"],
    "src-ycloud": ["qipeng-ecosystem", "regional-indonesia"],
    "src-qipeng": ["qipeng-ecosystem"],
    "src-yunpian": ["qipeng-ecosystem", "cpaas"],
    "src-simboss": ["qipeng-ecosystem"],
    "src-qipeng-group-media": ["qipeng-ecosystem"],
    "src-qipeng-overseas": ["qipeng-ecosystem", "regional-indonesia"],
}


def list_focus_area_ids() -> list[str]:
    return list(FOCUS_AREA_META.keys())


def focus_area_label(area_id: str) -> str:
    return FOCUS_AREA_META.get(area_id, {}).get("label") or area_id


def areas_for_source(source_id: str) -> list[str]:
    return list(SOURCE_FOCUS_AREAS.get(source_id) or [])


def sources_for_area(area_id: str) -> list[str]:
    return [sid for sid, areas in SOURCE_FOCUS_AREAS.items() if area_id in areas]


def _source_lookup() -> dict[str, dict[str, Any]]:
    import intel_sources_catalog

    return {s["id"]: s for s in intel_sources_catalog.RECOMMENDED_SOURCES}


def validate_mapping() -> list[str]:
    lookup = _source_lookup()
    errors: list[str] = []
    for sid in lookup:
        if sid not in SOURCE_FOCUS_AREAS:
            errors.append(f"catalog 源 {sid} 未在 intel_focus_areas.SOURCE_FOCUS_AREAS 登记")
    for sid in SOURCE_FOCUS_AREAS:
        if sid not in lookup:
            errors.append(f"focus_areas 登记了不存在的源 {sid}")
        for area in SOURCE_FOCUS_AREAS[sid]:
            if area not in FOCUS_AREA_META:
                errors.append(f"源 {sid} 引用了未知领域 {area}")
    return errors


def registry_summary() -> dict[str, Any]:
    lookup = _source_lookup()
    areas: dict[str, Any] = {}
    for area_id, meta in FOCUS_AREA_META.items():
        items = []
        for sid in sources_for_area(area_id):
            spec = lookup.get(sid)
            if not spec:
                continue
            cfg = spec.get("config_json") or {}
            items.append(
                {
                    "id": sid,
                    "name": spec.get("name"),
                    "tier": spec.get("tier"),
                    "source_type": spec.get("source_type"),
                    "homepage": cfg.get("homepage"),
                    "is_focus": bool(cfg.get("is_focus")),
                }
            )
        areas[area_id] = {
            "label": meta["label"],
            "description": meta["description"],
            "source_count": len(items),
            "sources": items,
        }
    return {
        "focus_areas": areas,
        "maintain": {
            "catalog": "intel_sources_catalog.py",
            "mapping": "intel_focus_areas.py",
            "doc": "docs/INTEL_SOURCES_REGISTRY.md",
            "cli": "python3 scripts/intel_sources_registry.py --area <id>",
        },
    }


def registry_markdown() -> str:
    lookup = _source_lookup()
    lines = [
        "# 资讯信息源 · 领域清单",
        "",
        "> **维护入口（改这里）：**",
        "> 1. 技术配置 → [`intel_sources_catalog.py`](../intel_sources_catalog.py)",
        "> 2. 领域归属 → [`intel_focus_areas.py`](../intel_focus_areas.py)",
        "> 3. 生成本页 → `python3 scripts/intel_sources_registry.py --write`",
        "",
        "问「现在有哪些领域、各扫哪些源」→ 看下方表格，或运行：",
        "",
        "```bash",
        "python3 scripts/intel_sources_registry.py --list-areas",
        "python3 scripts/intel_sources_registry.py --area voice-ai",
        "```",
        "",
    ]
    for area_id in FOCUS_AREA_META:
        meta = FOCUS_AREA_META[area_id]
        sids = sources_for_area(area_id)
        lines.append(f"## {meta['label']} (`{area_id}`)")
        lines.append("")
        lines.append(meta["description"])
        lines.append("")
        if not sids:
            lines.append("_（暂无登记源）_")
            lines.append("")
            continue
        lines.append("| id | 名称 | tier | 类型 | 首页 | 重点关注 |")
        lines.append("|----|------|------|------|------|----------|")
        for sid in sorted(sids):
            spec = lookup[sid]
            cfg = spec.get("config_json") or {}
            hp = cfg.get("homepage") or "—"
            focus = "是" if cfg.get("is_focus") else ""
            lines.append(
                f"| `{sid}` | {spec.get('name')} | {spec.get('tier')} "
                f"| {spec.get('source_type')} | {hp} | {focus} |"
            )
        lines.append("")
    unmapped = validate_mapping()
    if unmapped:
        lines.append("## ⚠ 映射校验")
        lines.append("")
        for msg in unmapped:
            lines.append(f"- {msg}")
        lines.append("")
    return "\n".join(lines)
