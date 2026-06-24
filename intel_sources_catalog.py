"""Recommended work-tier intel sources derived from Akinokoe AI 大模型周报 (152期域名统计).

See hermes-native/data/skills/search/llm-knowledge-graph + bilibili-video-extract.
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

# 152 期周报 Top 域名 + 策展 — 关注大模型/Agent 新闻的一等源
RECOMMENDED_WORK_SOURCES: list[dict[str, Any]] = [
    {
        "id": "src-bili-ai-weekly",
        "tier": "work",
        "source_type": "bilibili",
        "name": "AI 大模型周报 · Akinokoe",
        "config_json": {
            "seed_bvid": "BV1kwE165E5P",
            "series_mode": "ugc_season",
            "title_keywords": ["大模型周报", "AI 大模型周报", "产业周报"],
            "is_focus": True,
            "priority": 1,
            "note": "B站合集策展；每期附 10~30 条外链，152期共 400+ 域名",
        },
    },
    {
        "id": "src-xyz-wuyuan",
        "tier": "work",
        "source_type": "rss",
        "name": "五源小酒馆",
        "config_json": {
            "homepage": "https://www.xiaoyuzhoufm.com/podcast/6614ecf1ab706f6f5b1f1fba",
            "feed_url": "https://rsshub.rssforever.com/xiaoyuzhou/podcast/6614ecf1ab706f6f5b1f1fba",
            "podcast_id": "6614ecf1ab706f6f5b1f1fba",
            "platform": "xiaoyuzhou",
            "is_focus": True,
            "priority": 2,
            "max_new_per_sync": 3,
            "note": "小宇宙 · 五源资本创业/AI 访谈；RSS 经 RSSHub（生产可改自建实例 URL）",
        },
    },
    {
        "id": "src-openai",
        "tier": "work",
        "source_type": "official_site",
        "name": "OpenAI",
        "config_json": {
            "homepage": "https://openai.com/news",
            "feed_url": "https://openai.com/news/rss.xml",
            "domains": ["openai.com", "developers.openai.com"],
            "priority": 1,
            "tags": ["frontier-model", "agent", "voice", "realtime"],
            "search_queries": [
                "site:openai.com GPT Realtime OR voice OR speech-to-speech",
                "site:developers.openai.com realtime voice API",
            ],
        },
    },
    {
        "id": "src-anthropic",
        "tier": "work",
        "source_type": "official_site",
        "name": "Anthropic",
        "config_json": {
            "homepage": "https://www.anthropic.com/news",
            "domains": ["anthropic.com"],
            "priority": 1,
            "tags": ["frontier-model", "agent", "claude"],
            "search_queries": [
                "Anthropic Claude news announcement site:anthropic.com",
                "Anthropic model release last 3 days",
            ],
        },
    },
    {
        "id": "src-google-ai",
        "tier": "work",
        "source_type": "official_site",
        "name": "Google AI / DeepMind",
        "config_json": {
            "homepage": "https://blog.google/technology/ai/",
            "feed_url": "https://blog.google/technology/ai/rss/",
            "feed_urls": [
                "https://deepmind.google/blog/rss.xml",
                "https://research.google/blog/rss/",
            ],
            "domains": ["blog.google", "deepmind.google", "developers.googleblog.com", "research.google"],
            "priority": 1,
            "tags": ["gemini", "research", "voice", "tts"],
            "search_queries": [
                "site:blog.google Gemini TTS OR voice OR speech",
                "site:deepmind.google blog Gemini audio OR speech",
            ],
        },
    },
    {
        "id": "src-meta-ai",
        "tier": "work",
        "source_type": "official_site",
        "name": "Meta AI",
        "config_json": {
            "homepage": "https://ai.meta.com/blog/",
            "domains": ["ai.meta.com"],
            "priority": 2,
            "tags": ["open-source", "llama"],
            "search_queries": [
                "Meta AI Llama release site:ai.meta.com",
                "Llama model announcement last week",
            ],
        },
    },
    {
        "id": "src-mistral",
        "tier": "work",
        "source_type": "official_site",
        "name": "Mistral AI",
        "config_json": {
            "homepage": "https://mistral.ai/news",
            "domains": ["mistral.ai"],
            "priority": 2,
            "search_queries": [
                "Mistral AI model announcement site:mistral.ai",
                "Mistral release last 3 days",
            ],
        },
    },
    {
        "id": "src-xai",
        "tier": "work",
        "source_type": "official_site",
        "name": "xAI",
        "config_json": {
            "homepage": "https://x.ai/news",
            "domains": ["x.ai"],
            "priority": 2,
            "tags": ["grok"],
            "search_queries": [
                "xAI Grok announcement site:x.ai",
                "Grok API model update last 3 days",
            ],
        },
    },
    {
        "id": "src-qwen",
        "tier": "work",
        "source_type": "official_site",
        "name": "Qwen / 通义 / ModelScope",
        "config_json": {
            "homepage": "https://qwen.ai/blog",
            "domains": ["qwen.ai", "qwenlm.github.io", "modelscope.cn", "tongyi.aliyun.com", "chat.qwen.ai"],
            "priority": 2,
            "tags": ["china-vendor", "tts", "voice"],
            "publication_paths": ["/blog", "/blog/qwen", "/models/", "/mcp"],
            "search_queries": [
                "site:qwen.ai/blog Qwen 模型 发布",
                "site:qwen.ai/blog Qwen-TTS OR 语音合成",
                "site:qwenlm.github.io/blog Qwen 发布",
                "site:modelscope.cn/models Qwen 新模型",
            ],
            "note": "152期周报29条：qwen.ai/blog(17) · 含 Qwen3-TTS 等语音发布",
        },
    },
    {
        "id": "src-zhipu",
        "tier": "work",
        "source_type": "official_site",
        "name": "智谱 AI",
        "config_json": {
            "homepage": "https://z.ai/blog",
            "domains": ["z.ai", "docs.z.ai"],
            "priority": 2,
            "tags": ["china-vendor"],
            "publication_paths": ["/blog/", "/guides/"],
            "search_queries": [
                "site:z.ai/blog GLM 发布",
                "site:docs.z.ai/guides GLM 模型",
            ],
            "note": "152期周报5条均在 z.ai/blog 与 docs.z.ai/guides；zhipuai.cn 未出现",
        },
    },
    {
        "id": "src-hunyuan",
        "tier": "work",
        "source_type": "official_site",
        "name": "腾讯混元",
        "config_json": {
            "homepage": "https://llm.hunyuan.tencent.com",
            "domains": [
                "llm.hunyuan.tencent.com",
                "hunyuan.tencent.com",
                "yuanbao.tencent.com",
                "hunyuan-image.com",
                "hunyuanocr.org",
                "3d.hunyuan.tencent.com",
                "ardot.tencent.com",
            ],
            "priority": 2,
            "tags": ["china-vendor"],
            "publication_paths": ["/blog", "/image", "/motion"],
            "search_queries": [
                "site:llm.hunyuan.tencent.com 混元 发布",
                "site:hunyuan.tencent.com 混元 模型",
                "site:yuanbao.tencent.com 腾讯 元宝 大模型",
            ],
            "note": "152期周报11条：llm.hunyuan.tencent.com · hunyuan.tencent.com/image · yuanbao 等",
        },
    },
    {
        "id": "src-kimi",
        "tier": "work",
        "source_type": "official_site",
        "name": "月之暗面 Kimi",
        "config_json": {
            "homepage": "https://www.kimi.com/blog",
            "domains": ["kimi.com", "kimi.moonshot.cn"],
            "priority": 2,
            "tags": ["china-vendor"],
            "publication_paths": ["/blog/", "/features/", "/products/"],
            "search_queries": [
                "site:kimi.com/blog Kimi 模型 发布",
                "site:kimi.com/products OR site:kimi.com/features Kimi",
            ],
            "note": "152期周报4条：kimi.com/blog · /features · /products",
        },
    },
    {
        "id": "src-minimax",
        "tier": "work",
        "source_type": "official_site",
        "name": "MiniMax",
        "config_json": {
            "homepage": "https://www.minimax.io/news",
            "domains": ["minimax.io", "minimaxi.com", "agent.minimax.io", "hailuoai.video", "api.minimax.chat"],
            "priority": 2,
            "tags": ["china-vendor", "tts", "voice"],
            "publication_paths": ["/news/", "/audio/"],
            "search_queries": [
                "site:minimax.io/news MiniMax 发布",
                "site:minimaxi.com/news MiniMax 模型",
                "site:minimax.io/news MiniMax Speech OR 语音 OR Music",
            ],
            "note": "152期周报16条：minimax.io/news · 含 Speech/Music 语音产品线",
        },
    },
    {
        "id": "src-baichuan",
        "tier": "work",
        "source_type": "official_site",
        "name": "百川智能",
        "config_json": {
            "homepage": "https://platform.baichuan-ai.com",
            "domains": ["platform.baichuan-ai.com", "npc.baichuan-ai.com", "ying.baichuan-ai.com", "baichuan-ai.com"],
            "priority": 2,
            "tags": ["china-vendor"],
            "publication_paths": ["/finPage", "/index", "/chat", "/home"],
            "search_queries": [
                "site:platform.baichuan-ai.com OR site:baichuan-ai.com 百川 发布",
                "site:ying.baichuan-ai.com 百川 模型",
            ],
            "note": "152期周报4条：platform · npc · ying · baichuan-ai.com/home",
        },
    },
    {
        "id": "src-tiangong",
        "tier": "work",
        "source_type": "official_site",
        "name": "天工 AI",
        "config_json": {
            "homepage": "https://model-platform.tiangong.cn",
            "domains": ["model-platform.tiangong.cn"],
            "priority": 3,
            "tags": ["china-vendor"],
            "search_queries": [
                "site:model-platform.tiangong.cn 天工 大模型",
            ],
            "note": "152期周报1条：model-platform.tiangong.cn",
        },
    },
    {
        "id": "src-bytedance-seed",
        "tier": "work",
        "source_type": "official_site",
        "name": "ByteDance Seed / 火山",
        "config_json": {
            "homepage": "https://seed.bytedance.com/zh/blog",
            "domains": ["seed.bytedance.com", "volcengine.com", "promptpilot.volcengine.com"],
            "priority": 2,
            "tags": ["china-vendor", "voice"],
            "publication_paths": ["/en/", "/zh/blog", "/docs/"],
            "search_queries": [
                "site:seed.bytedance.com Seed 模型 发布",
                "site:volcengine.com/docs 豆包 大模型",
                "site:volcengine.com/docs/6561 豆包语音 OR TTS OR ASR OR 实时语音",
            ],
            "note": "152期周报12条：seed.bytedance.com · volcengine 豆包语音 docs/6561",
        },
    },
    {
        "id": "src-deepseek",
        "tier": "work",
        "source_type": "official_site",
        "name": "DeepSeek",
        "config_json": {
            "homepage": "https://api-docs.deepseek.com/news",
            "domains": ["api-docs.deepseek.com"],
            "priority": 2,
            "tags": ["china-vendor"],
            "publication_paths": ["/news/"],
            "search_queries": [
                "site:api-docs.deepseek.com/news DeepSeek 模型 发布",
                "DeepSeek R1 V3 site:api-docs.deepseek.com/news",
            ],
            "note": "152期周报3条均在 api-docs.deepseek.com/news/*，非 deepseek.com 首页",
        },
    },
    {
        "id": "src-kling",
        "tier": "work",
        "source_type": "official_site",
        "name": "快手可灵",
        "config_json": {
            "homepage": "https://app.klingai.com/cn",
            "domains": ["app.klingai.com", "klingai.com"],
            "priority": 3,
            "tags": ["china-vendor", "video"],
            "publication_paths": ["/cn", "/global"],
            "search_queries": [
                "site:app.klingai.com 可灵 Kling 发布",
            ],
            "note": "152期周报3条均在 app.klingai.com/cn|global",
        },
    },
    {
        "id": "src-vidu",
        "tier": "work",
        "source_type": "official_site",
        "name": "生数科技 Vidu",
        "config_json": {
            "homepage": "https://www.vidu.com/zh/create",
            "domains": ["vidu.com", "vidu.studio"],
            "priority": 3,
            "tags": ["china-vendor", "video"],
            "publication_paths": ["/zh/create", "/create/"],
            "search_queries": [
                "site:vidu.com Vidu 视频 发布",
            ],
            "note": "152期周报6条：vidu.com/zh/create · vidu.studio",
        },
    },
    {
        "id": "src-claude",
        "tier": "work",
        "source_type": "official_site",
        "name": "Claude / Anthropic 产品",
        "config_json": {
            "homepage": "https://claude.com/blog",
            "domains": ["claude.com", "code.claude.com"],
            "priority": 2,
            "tags": ["agent", "coding"],
            "search_queries": [
                "Claude blog Agent announcement site:claude.com",
                "Claude Code update last 3 days",
            ],
        },
    },
    {
        "id": "src-huggingface",
        "tier": "work",
        "source_type": "official_site",
        "name": "Hugging Face",
        "config_json": {
            "homepage": "https://huggingface.co/blog",
            "feed_url": "https://huggingface.co/blog/feed.xml",
            "domains": ["huggingface.co"],
            "priority": 2,
            "tags": ["open-source", "models"],
        },
    },
    {
        "id": "src-nvidia-ai",
        "tier": "work",
        "source_type": "official_site",
        "name": "NVIDIA AI Blog",
        "config_json": {
            "homepage": "https://blogs.nvidia.com/blog/category/ai/",
            "domains": ["blogs.nvidia.com", "developer.nvidia.com", "research.nvidia.com", "nvidia.com"],
            "priority": 3,
            "tags": ["infra", "nemotron"],
        },
    },
    {
        "id": "src-thinking-machines",
        "tier": "work",
        "source_type": "official_site",
        "name": "Thinking Machines",
        "config_json": {
            "homepage": "https://thinkingmachines.ai/blog/",
            "domains": ["thinkingmachines.ai"],
            "priority": 2,
            "tags": ["research", "infra"],
        },
    },
    {
        "id": "src-nous",
        "tier": "work",
        "source_type": "official_site",
        "name": "Nous Research / Hermes",
        "config_json": {
            "homepage": "https://nousresearch.com/blog",
            "domains": ["nousresearch.com", "hermes-agent.nousresearch.com"],
            "priority": 3,
            "tags": ["agent", "open-source"],
        },
    },
    {
        "id": "src-stanford-hai",
        "tier": "work",
        "source_type": "official_site",
        "name": "Stanford HAI · AI Index",
        "config_json": {
            "homepage": "https://hai.stanford.edu/ai-index",
            "domains": ["hai.stanford.edu"],
            "priority": 3,
            "tags": ["trends", "report"],
        },
    },
    {
        "id": "src-arxiv-survey",
        "tier": "work",
        "source_type": "rss",
        "name": "arXiv cs.AI / cs.CL（经策展）",
        "config_json": {
            "feed_url": "https://rss.arxiv.org/rss/cs.AI",
            "domains": ["arxiv.org"],
            "priority": 4,
            "note": "噪声大；仅收录与当前目标/大模型/Agent 强相关论文",
        },
    },
    {
        "id": "src-elevenlabs",
        "tier": "work",
        "source_type": "official_site",
        "name": "ElevenLabs",
        "config_json": {
            "homepage": "https://elevenlabs.io/blog",
            "domains": ["elevenlabs.io"],
            "publication_paths": ["/blog", "/docs", "/app/speech-to-text"],
            "priority": 1,
            "is_focus": True,
            "tags": ["tts", "asr", "voice-ai", "agent"],
            "search_queries": [
                "site:elevenlabs.io/blog OR site:elevenlabs.io/docs 发布 OR launch",
                "ElevenLabs Scribe OR Agents OR TTS site:elevenlabs.io",
            ],
            "note": "周报高频：TTS/ASR/Agents；必看海外语音栈",
        },
    },
    {
        "id": "src-funaudio-cosyvoice",
        "tier": "work",
        "source_type": "official_site",
        "name": "FunAudioLLM · CosyVoice / SenseVoice",
        "config_json": {
            "homepage": "https://funaudiollm.github.io/",
            "domains": [
                "funaudiollm.github.io",
                "fun-audio-llm.github.io",
                "github.com",
                "modelscope.cn",
            ],
            "publication_paths": ["/cosyvoice3/", "/cosyvoice2/"],
            "priority": 1,
            "is_focus": True,
            "tags": ["tts", "asr", "china-vendor", "alibaba"],
            "search_queries": [
                "site:funaudiollm.github.io CosyVoice OR SenseVoice 发布",
                "site:github.com/FunAudioLLM/CosyVoice release OR CosyVoice3",
                "site:modelscope.cn/models FunAudioLLM CosyVoice",
            ],
            "note": "阿里 FunAudioLLM 团队；CosyVoice TTS + SenseVoice ASR 官方发布页",
        },
    },
    {
        "id": "src-doubao-voice",
        "tier": "work",
        "source_type": "official_site",
        "name": "豆包语音 · 火山引擎",
        "config_json": {
            "homepage": "https://www.volcengine.com/docs/6561",
            "domains": ["volcengine.com", "openspeech.bytedance.com"],
            "publication_paths": ["/docs/6561"],
            "priority": 1,
            "is_focus": True,
            "tags": ["tts", "asr", "voice-ai", "china-vendor", "realtime"],
            "search_queries": [
                "site:volcengine.com/docs/6561 豆包语音 更新 OR 大模型 OR 实时",
                "site:volcengine.com/docs/6561 端到端实时语音 OR TTS OR ASR",
            ],
            "note": "字节豆包语音官方文档区；TTS/ASR/端到端 Realtime API",
        },
    },
    {
        "id": "src-fish-audio",
        "tier": "work",
        "source_type": "official_site",
        "name": "Fish Audio · Fish Speech",
        "config_json": {
            "homepage": "https://fish.audio/blog/",
            "domains": ["fish.audio", "speech.fish.audio", "github.com"],
            "publication_paths": ["/blog/"],
            "priority": 2,
            "is_focus": True,
            "tags": ["tts", "voice-ai", "china-vendor", "open-source"],
            "search_queries": [
                "site:fish.audio/blog Fish Speech OR Fish Audio 发布",
                "site:github.com/fishaudio/fish-speech release",
            ],
            "note": "国内开源语音栈代表；fish.audio/blog + GitHub releases",
        },
    },
    {
        "id": "src-deepgram",
        "tier": "work",
        "source_type": "official_site",
        "name": "Deepgram",
        "config_json": {
            "homepage": "https://deepgram.com/learn",
            "domains": ["deepgram.com", "developers.deepgram.com"],
            "publication_paths": ["/learn", "/changelog"],
            "priority": 2,
            "is_focus": True,
            "tags": ["asr", "tts", "voice-ai"],
            "search_queries": [
                "site:deepgram.com/learn OR site:developers.deepgram.com model OR release",
                "Deepgram voice agent OR speech-to-text launch",
            ],
            "note": "海外 ASR/语音 Agent API 一线厂商",
        },
    },
    {
        "id": "src-inworld",
        "tier": "work",
        "source_type": "official_site",
        "name": "Inworld AI",
        "config_json": {
            "homepage": "https://inworld.ai/blog",
            "domains": ["inworld.ai"],
            "priority": 2,
            "tags": ["voice-ai", "realtime", "agent"],
            "search_queries": [
                "site:inworld.ai blog voice OR realtime OR TTS",
                "Inworld AI speech model release",
            ],
            "note": "周报收录：实时语音模型",
        },
    },
    {
        "id": "src-yiwise",
        "tier": "work",
        "source_type": "official_site",
        "name": "一知智能",
        "config_json": {
            "homepage": "https://www.yiwise.com/",
            "domains": ["yiwise.com"],
            "priority": 1,
            "is_focus": True,
            "tags": ["ai-outbound", "china-vendor", "voice-agent"],
            "search_queries": [
                "site:yiwise.com 一知 产品 OR 发布 OR 合作",
                "一知智能 AI外呼 OR 呼叫中心 OR 太一 大模型",
            ],
            "note": "国内 AI 外呼/互动营销 Agent 必看",
        },
    },
    {
        "id": "src-byai",
        "tier": "work",
        "source_type": "official_site",
        "name": "百应科技 BYAI",
        "config_json": {
            "homepage": "https://www.byai.com/",
            "domains": ["byai.com"],
            "priority": 1,
            "is_focus": True,
            "tags": ["ai-outbound", "china-vendor", "voice-agent", "whatsapp"],
            "search_queries": [
                "site:byai.com 百应 OR BYAI 产品 OR Agent OR 发布",
                "百应科技 AI外呼 OR Gravity OR WhatsApp 语音",
            ],
            "note": "国内 AI 外呼/全渠道客户运营 Agent；含 WhatsApp 出海",
        },
    },
    {
        "id": "src-bland-ai",
        "tier": "work",
        "source_type": "official_site",
        "name": "Bland AI",
        "config_json": {
            "homepage": "https://www.bland.ai/changelog",
            "domains": ["bland.ai"],
            "publication_paths": ["/changelog"],
            "priority": 2,
            "is_focus": True,
            "tags": ["ai-outbound", "voice-agent", "global"],
            "search_queries": [
                "site:bland.ai changelog OR blog OR product",
                "Bland AI outbound voice agent launch",
            ],
            "note": "海外原生 AI outbound 代表；官方 changelog",
        },
    },
    {
        "id": "src-retell-ai",
        "tier": "work",
        "source_type": "official_site",
        "name": "Retell AI",
        "config_json": {
            "homepage": "https://www.retellai.com/",
            "domains": ["retellai.com", "docs.retellai.com"],
            "priority": 2,
            "is_focus": True,
            "tags": ["ai-outbound", "voice-agent", "global"],
            "search_queries": [
                "site:retellai.com OR site:docs.retellai.com release OR changelog",
                "Retell AI voice agent product update",
            ],
            "note": "海外低延迟语音 Agent 平台",
        },
    },
    {
        "id": "src-vapi-ai",
        "tier": "work",
        "source_type": "official_site",
        "name": "Vapi",
        "config_json": {
            "homepage": "https://vapi.ai/blog",
            "domains": ["vapi.ai", "docs.vapi.ai"],
            "publication_paths": ["/blog", "/changelog"],
            "priority": 2,
            "is_focus": True,
            "tags": ["ai-outbound", "voice-agent", "global"],
            "search_queries": [
                "site:vapi.ai/blog OR site:docs.vapi.ai/changelog shipped OR release",
                "Vapi voice API platform update",
            ],
            "note": "海外 Voice API 编排平台；blog + docs changelog",
        },
    },
    {
        "id": "src-poly-ai",
        "tier": "work",
        "source_type": "official_site",
        "name": "PolyAI",
        "config_json": {
            "homepage": "https://poly.ai/news/",
            "domains": ["poly.ai"],
            "publication_paths": ["/news/"],
            "priority": 2,
            "tags": ["ai-outbound", "contact-center", "global"],
            "search_queries": [
                "site:poly.ai/news voice OR contact center OR launch",
                "PolyAI enterprise voice assistant news",
            ],
            "note": "海外企业语音客服/呼叫中心 AI",
        },
    },
    {
        "id": "src-twilio",
        "tier": "work",
        "source_type": "official_site",
        "name": "Twilio",
        "config_json": {
            "homepage": "https://www.twilio.com/en-us/changelog",
            "domains": ["twilio.com"],
            "publication_paths": ["/en-us/changelog"],
            "priority": 2,
            "is_focus": True,
            "tags": ["voice-route", "sms", "cpaas", "global"],
            "search_queries": [
                "site:twilio.com/changelog Voice OR SMS OR WhatsApp",
                "Twilio CPaaS voice API release",
            ],
            "note": "海外语音线路/短信 CPaaS 一线；官方 changelog",
        },
    },
    {
        "id": "src-sinch",
        "tier": "work",
        "source_type": "official_site",
        "name": "Sinch",
        "config_json": {
            "homepage": "https://www.sinch.com/newsroom/",
            "domains": ["sinch.com"],
            "priority": 3,
            "tags": ["voice-route", "sms", "cpaas", "global"],
            "search_queries": [
                "site:sinch.com/newsroom voice OR SMS OR CPaaS",
                "Sinch A2P messaging voice API launch",
            ],
            "note": "海外 CPaaS / 国际短信与语音",
        },
    },
    {
        "id": "src-infobip",
        "tier": "work",
        "source_type": "official_site",
        "name": "Infobip",
        "config_json": {
            "homepage": "https://www.infobip.com/news",
            "domains": ["infobip.com"],
            "priority": 3,
            "tags": ["voice-route", "sms", "cpaas", "whatsapp", "global"],
            "search_queries": [
                "site:infobip.com/news voice OR SMS OR WhatsApp OR RCS",
                "Infobip CPaaS product launch",
            ],
            "note": "海外 CPaaS；WhatsApp/SMS/语音",
        },
    },
    {
        "id": "src-indonesia-ai-media",
        "tier": "work",
        "source_type": "web_search",
        "name": "印尼 · AI/大模型落地（定向媒体）",
        "config_json": {
            "domains": [
                "techinasia.com",
                "jakartapost.com",
                "detik.com",
                "kompas.com",
                "tempo.co",
                "gojek.com",
                "tokopedia.com",
            ],
            "priority": 2,
            "is_focus": True,
            "tags": ["indonesia", "sea", "llm-landing"],
            "search_queries": [
                "site:techinasia.com Indonesia LLM OR AI deployment",
                "site:jakartapost.com OR site:detik.com Indonesia artificial intelligence 大模型",
                "Indonesia WhatsApp AI enterprise adoption site:techinasia.com OR site:detik.com",
            ],
            "note": "限定域名；印尼大模型/AI 产品落地报道（非泛搜）",
        },
    },
    {
        "id": "src-mexico-ai-media",
        "tier": "work",
        "source_type": "web_search",
        "name": "墨西哥 · AI/大模型落地（定向媒体）",
        "config_json": {
            "domains": [
                "eluniversal.com.mx",
                "expansion.mx",
                "forbes.com.mx",
                "mexico.businessinsider.com",
                "techcrunch.com",
            ],
            "priority": 2,
            "is_focus": True,
            "tags": ["mexico", "latam", "llm-landing"],
            "search_queries": [
                "site:expansion.mx OR site:eluniversal.com.mx inteligencia artificial OR IA",
                "Mexico LLM OR AI deployment site:techcrunch.com OR site:forbes.com.mx",
                "Latin America AI voice SMS enterprise site:expansion.mx",
            ],
            "note": "限定域名；墨西哥/拉美 AI 落地报道",
        },
    },
]

# 公司 tier — 企朋集团及 YCloud 生态（官网 + 文档 + 第三方报道）
RECOMMENDED_COMPANY_SOURCES: list[dict[str, Any]] = [
    {
        "id": "src-ycloud",
        "tier": "company",
        "source_type": "official_site",
        "name": "YCloud",
        "config_json": {
            "homepage": "https://www.ycloud.com/",
            "domains": ["ycloud.com", "helpdocs.ycloud.com", "docs.ycloud.com"],
            "publication_paths": [
                "/help-center/update-log",
                "/reference/changelog",
                "/id/",
                "/partner-center",
            ],
            "priority": 1,
            "is_focus": True,
            "tags": ["company", "ycloud", "whatsapp-bsp", "qipeng-group"],
            "search_queries": [
                "site:helpdocs.ycloud.com YCloud 更新 OR changelog",
                "site:docs.ycloud.com/reference/changelog YCloud API",
                "YCloud WhatsApp BSP Meta 产品 发布 OR 更新",
                "site:ycloud.com/id YCloud Indonesia WhatsApp",
                "YCloud Jakarta Indonesia hiring OR partner OR customer",
            ],
            "note": "Meta 官方 BSP；helpdocs 更新日志 + docs API changelog",
        },
    },
    {
        "id": "src-qipeng",
        "tier": "company",
        "source_type": "official_site",
        "name": "浙江企朋网络",
        "config_json": {
            "homepage": "https://www.qipeng.com/",
            "domains": ["qipeng.com"],
            "publication_paths": ["/"],
            "priority": 2,
            "is_focus": True,
            "tags": ["company", "qipeng-group"],
            "search_queries": [
                "site:qipeng.com 企朋 新闻 OR 产品 OR 报道",
                "企朋网络 YCloud 云片 SIMBOSS 动态",
            ],
            "note": "集团母公司；YCloud International 由 QIPENG International 控股",
        },
    },
    {
        "id": "src-yunpian",
        "tier": "company",
        "source_type": "official_site",
        "name": "云片 Yunpian",
        "config_json": {
            "homepage": "https://www.yunpian.com/",
            "domains": ["yunpian.com"],
            "publication_paths": ["/about"],
            "priority": 2,
            "is_focus": True,
            "tags": ["company", "qipeng-group", "cloud-comms", "sms", "voice"],
            "search_queries": [
                "site:yunpian.com 云片 产品 更新 OR 发布",
                "云片 国际短信 出海 数据出境 云通讯 AI外呼",
                "Yunpian international SMS global expansion voice",
            ],
            "note": "企朋旗下云通讯产品线",
        },
    },
    {
        "id": "src-simboss",
        "tier": "company",
        "source_type": "official_site",
        "name": "SIMBOSS",
        "config_json": {
            "homepage": "https://www.simboss.com/",
            "domains": ["simboss.com"],
            "publication_paths": ["/", "/www/production/international-card"],
            "priority": 2,
            "tags": ["company", "qipeng-group", "iot"],
            "search_queries": [
                "site:simboss.com SIMBOSS 物联网 产品 OR 动态",
                "site:simboss.com 国际物联网卡 出海 OR 海外",
                "SIMBOSS international IoT card global expansion",
            ],
            "note": "企朋旗下物联网卡 / VPDN 产品线",
        },
    },
    {
        "id": "src-qipeng-group-media",
        "tier": "company",
        "source_type": "web_search",
        "name": "企朋/YCloud 行业报道",
        "config_json": {
            "domains": [
                "36kr.com",
                "jiqizhixin.com",
                "huxiu.com",
                "sohu.com",
                "ithome.com",
                "cls.cn",
            ],
            "priority": 2,
            "is_focus": True,
            "tags": ["company", "qipeng-group", "media"],
            "search_queries": [
                "YCloud OR 企朋 OR 云片 WhatsApp BSP 融资 产品 合作",
                "YCloud International WhatsApp business API 新闻",
                "企朋网络 浙江 云通讯 物联网 行业 报道",
                "YCloud Indonesia OR 印尼 WhatsApp BSP 出海",
            ],
            "note": "第三方媒体与行业报道，不限官网",
        },
    },
    {
        "id": "src-qipeng-overseas",
        "tier": "company",
        "source_type": "web_search",
        "name": "企朋/YCloud 海外业务",
        "config_json": {
            "homepage": "https://www.ycloud.com/id/about-us",
            "domains": [
                "ycloud.com",
                "yunpian.com",
                "simboss.com",
                "techinasia.com",
                "jakartapost.com",
                "detik.com",
                "kompas.com",
                "accesswire.com",
                "linkedin.com",
                "finance.yahoo.com",
            ],
            "priority": 1,
            "is_focus": True,
            "tags": ["company", "qipeng-group", "overseas", "indonesia", "sea"],
            "regions": [
                "Indonesia",
                "Singapore",
                "Southeast Asia",
                "Middle East",
                "Africa",
                "global",
            ],
            "search_queries": [
                "YCloud WhatsApp Indonesia Jakarta partner OR hiring OR expansion",
                "YCloud International Singapore Southeast Asia WhatsApp BSP",
                "企朋 OR 云片 OR SIMBOSS 出海 印尼 OR 东南亚 OR 中东 OR 非洲",
                "Yunpian OR SIMBOSS international SMS IoT overseas market",
                "YCloud WhatsApp Middle East OR Africa OR Latin America customer",
            ],
            "note": "印尼及全球出海：YCloud 本地化站点、招聘/伙伴、云片国际短信、SIMBOSS 国际物联卡；含 Tech in Asia 等东南亚媒体",
        },
    },
]

RECOMMENDED_SOURCES: list[dict[str, Any]] = (
    RECOMMENDED_WORK_SOURCES + RECOMMENDED_COMPANY_SOURCES
)

SOURCE_TIER_SUMMARY = """
## 大模型资讯 — 信息源对齐 152 期 AI 大模型周报外链统计

**聚合（最高性价比）**  
Akinokoe B站「AI 大模型周报」— 每期 10~30 条已筛选外链

**国内厂商 — 按周报实际发布页（非官网首页）**  
| 厂商 | 周报引用域名/路径 |
|------|------------------|
| DeepSeek | api-docs.deepseek.com/news/* |
| 智谱 | z.ai/blog · docs.z.ai/guides |
| Qwen/阿里 | qwen.ai/blog · qwenlm.github.io/blog · modelscope.cn/models |
| 腾讯混元 | llm.hunyuan.tencent.com · hunyuan.tencent.com/image · yuanbao |
| Kimi | kimi.com/blog · /features · /products |
| MiniMax | minimax.io/news · minimaxi.com/news |
| 百川 | platform.baichuan-ai.com · ying.baichuan-ai.com |
| 字节 Seed | seed.bytedance.com/en|zh · volcengine.com/docs |
| 可灵/Vidu/天工 | app.klingai.com · vidu.com/zh/create · model-platform.tiangong.cn |

**海外** — OpenAI · Anthropic · Google/DeepMind · Meta · Mistral · xAI · Claude · HF · NVIDIA

**语音 AI（定向 official_site，对齐周报外链口径）**  
| 厂商 | 发布页/域名 |
|------|-------------|
| ElevenLabs | elevenlabs.io/blog · /docs |
| CosyVoice/SenseVoice | funaudiollm.github.io · github.com/FunAudioLLM |
| 豆包语音 | volcengine.com/docs/6561 |
| Qwen-TTS | qwen.ai/blog |
| MiniMax Speech | minimax.io/news |
| Fish Speech | fish.audio/blog |
| OpenAI Realtime | openai.com · developers.openai.com |
| Deepgram / Inworld | deepgram.com · inworld.ai/blog |

**AI 外呼 · 海外 CPaaS（定向源）**  
一知 · 百应 · Bland · Retell · Vapi · PolyAI · Twilio · Sinch · Infobip

**区域落地** — 印尼/墨西哥限定域名 web_search（techinasia · detik · expansion.mx 等）

**说明**  
周报 1496 条外链中仅 6 条来自国内媒体（5×微信公众号 · 1×虎嗅），
厂商动态几乎全部指向上述 **blog/news/docs 发布页**，而非 zhipuai.cn / deepseek.com 等首页。
"""

# 曾误加、与周报口径不一致的源 — ensure 时自动禁用
DEPRECATED_SOURCE_IDS = (
    "src-qbitai",
    "src-jiqizhixin",
    "src-infoq-cn",
    "src-36kr",
    "src-modelscope",
    "src-volcengine",
    # v1.7.109：泛搜 web_search 源，改为一等 official_site
    "src-work-voice-stack",
    "src-work-ai-outbound-cn",
    "src-work-ai-outbound-global",
    "src-work-overseas-comms",
    "src-work-indonesia-llm",
    "src-work-mexico-llm",
)


def ensure_recommended_sources(conn: sqlite3.Connection) -> int:
    import intel_client

    intel_client.ensure_intel_tables(conn)
    for sid in DEPRECATED_SOURCE_IDS:
        conn.execute(
            "UPDATE intel_sources SET enabled=0, updated_at=datetime('now') WHERE id=?",
            (sid,),
        )
    added = 0
    for spec in RECOMMENDED_SOURCES:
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
            added += 1
    conn.commit()
    return added
