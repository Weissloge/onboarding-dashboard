"""Default user_focus for intel sync — 辅助策展过滤；一等源见 intel_sources_catalog。"""
from __future__ import annotations

import os

# 与 catalog 定向源对齐的实体名/产品名（非泛词堆砌）
DEFAULT_USER_FOCUS: list[str] = [
    # 大模型 · Agent（基线，与 152 期周报口径一致）
    "大模型",
    "Agent",
    "MCP",
    # 语音 AI — 必看厂商/产品
    "ElevenLabs",
    "CosyVoice",
    "SenseVoice",
    "豆包语音",
    "Qwen-TTS",
    "MiniMax Speech",
    "Fish Speech",
    "OpenAI Realtime",
    "Deepgram",
    # AI 外呼
    "一知智能",
    "百应",
    "Bland AI",
    "Retell",
    "Vapi",
    "PolyAI",
    # 企朋生态 + 海外 CPaaS
    "YCloud",
    "云片",
    "Twilio",
    "Infobip",
    # 区域落地（配合 src-indonesia/mexico-ai-media）
    "印尼 AI",
    "墨西哥 AI",
]


def default_user_focus() -> list[str]:
    """Env `INTEL_USER_FOCUS` 逗号分隔可覆盖；否则用 DEFAULT_USER_FOCUS。"""
    raw = os.environ.get("INTEL_USER_FOCUS", "").strip()
    if raw:
        parts = [p.strip() for p in raw.replace("，", ",").split(",") if p.strip()]
        if parts:
            return parts
    return list(DEFAULT_USER_FOCUS)
