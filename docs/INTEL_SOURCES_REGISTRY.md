# 资讯信息源 · 领域清单

> **维护入口（改这里）：**
> 1. 技术配置 → [`intel_sources_catalog.py`](../intel_sources_catalog.py)
> 2. 领域归属 → [`intel_focus_areas.py`](../intel_focus_areas.py)
> 3. 生成本页 → `python3 scripts/intel_sources_registry.py --write`

问「现在有哪些领域、各扫哪些源」→ 看下方表格，或运行：

```bash
python3 scripts/intel_sources_registry.py --list-areas
python3 scripts/intel_sources_registry.py --area voice-ai
```

## 大模型 · 周报聚合 (`llm-aggregator`)

B 站 AI 大模型周报；每期 10~30 条已筛选外链，152 期域名统计基线

| id | 名称 | tier | 类型 | 首页 | 重点关注 |
|----|------|------|------|------|----------|
| `src-bili-ai-weekly` | AI 大模型周报 · Akinokoe | work | bilibili | — | 是 |

## 大模型 · 海外前沿 (`llm-global`)

OpenAI、Anthropic、Google、Meta 等 frontier 模型与 Agent

| id | 名称 | tier | 类型 | 首页 | 重点关注 |
|----|------|------|------|------|----------|
| `src-anthropic` | Anthropic | work | official_site | https://www.anthropic.com/news |  |
| `src-claude` | Claude / Anthropic 产品 | work | official_site | https://claude.com/blog |  |
| `src-google-ai` | Google AI / DeepMind | work | official_site | https://blog.google/technology/ai/ |  |
| `src-huggingface` | Hugging Face | work | official_site | https://huggingface.co/blog |  |
| `src-meta-ai` | Meta AI | work | official_site | https://ai.meta.com/blog/ |  |
| `src-mistral` | Mistral AI | work | official_site | https://mistral.ai/news |  |
| `src-nous` | Nous Research / Hermes | work | official_site | https://nousresearch.com/blog |  |
| `src-nvidia-ai` | NVIDIA AI Blog | work | official_site | https://blogs.nvidia.com/blog/category/ai/ |  |
| `src-openai` | OpenAI | work | official_site | https://openai.com/news |  |
| `src-thinking-machines` | Thinking Machines | work | official_site | https://thinkingmachines.ai/blog/ |  |
| `src-xai` | xAI | work | official_site | https://x.ai/news |  |

## 大模型 · 国内厂商 (`llm-china`)

Qwen、智谱、混元、Kimi、MiniMax、DeepSeek、Seed 等国内发布页

| id | 名称 | tier | 类型 | 首页 | 重点关注 |
|----|------|------|------|------|----------|
| `src-baichuan` | 百川智能 | work | official_site | https://platform.baichuan-ai.com |  |
| `src-bytedance-seed` | ByteDance Seed / 火山 | work | official_site | https://seed.bytedance.com/zh/blog |  |
| `src-deepseek` | DeepSeek | work | official_site | https://api-docs.deepseek.com/news |  |
| `src-hunyuan` | 腾讯混元 | work | official_site | https://llm.hunyuan.tencent.com |  |
| `src-kimi` | 月之暗面 Kimi | work | official_site | https://www.kimi.com/blog |  |
| `src-kling` | 快手可灵 | work | official_site | https://app.klingai.com/cn |  |
| `src-minimax` | MiniMax | work | official_site | https://www.minimax.io/news |  |
| `src-qwen` | Qwen / 通义 / ModelScope | work | official_site | https://qwen.ai/blog |  |
| `src-tiangong` | 天工 AI | work | official_site | https://model-platform.tiangong.cn |  |
| `src-vidu` | 生数科技 Vidu | work | official_site | https://www.vidu.com/zh/create |  |
| `src-zhipu` | 智谱 AI | work | official_site | https://z.ai/blog |  |

## 语音 AI (`voice-ai`)

TTS、ASR、端到端 Realtime 语音；ElevenLabs、CosyVoice、豆包语音等

| id | 名称 | tier | 类型 | 首页 | 重点关注 |
|----|------|------|------|------|----------|
| `src-bytedance-seed` | ByteDance Seed / 火山 | work | official_site | https://seed.bytedance.com/zh/blog |  |
| `src-deepgram` | Deepgram | work | official_site | https://deepgram.com/learn | 是 |
| `src-doubao-voice` | 豆包语音 · 火山引擎 | work | official_site | https://www.volcengine.com/docs/6561 | 是 |
| `src-elevenlabs` | ElevenLabs | work | official_site | https://elevenlabs.io/blog | 是 |
| `src-fish-audio` | Fish Audio · Fish Speech | work | official_site | https://fish.audio/blog/ | 是 |
| `src-funaudio-cosyvoice` | FunAudioLLM · CosyVoice / SenseVoice | work | official_site | https://funaudiollm.github.io/ | 是 |
| `src-google-ai` | Google AI / DeepMind | work | official_site | https://blog.google/technology/ai/ |  |
| `src-inworld` | Inworld AI | work | official_site | https://inworld.ai/blog |  |
| `src-minimax` | MiniMax | work | official_site | https://www.minimax.io/news |  |
| `src-openai` | OpenAI | work | official_site | https://openai.com/news |  |
| `src-qwen` | Qwen / 通义 / ModelScope | work | official_site | https://qwen.ai/blog |  |
| `src-xai` | xAI | work | official_site | https://x.ai/news |  |

## AI 外呼 (`ai-outbound`)

国内（一知、百应）与海外原生（Bland、Retell、Vapi、PolyAI）

| id | 名称 | tier | 类型 | 首页 | 重点关注 |
|----|------|------|------|------|----------|
| `src-bland-ai` | Bland AI | work | official_site | https://www.bland.ai/changelog | 是 |
| `src-byai` | 百应科技 BYAI | work | official_site | https://www.byai.com/ | 是 |
| `src-poly-ai` | PolyAI | work | official_site | https://poly.ai/news/ |  |
| `src-retell-ai` | Retell AI | work | official_site | https://www.retellai.com/ | 是 |
| `src-vapi-ai` | Vapi | work | official_site | https://vapi.ai/blog | 是 |
| `src-yiwise` | 一知智能 | work | official_site | https://www.yiwise.com/ | 是 |

## 海外 CPaaS · 语音线路/短信 (`cpaas`)

Twilio、Sinch、Infobip 等国际语音与 A2P 通道

| id | 名称 | tier | 类型 | 首页 | 重点关注 |
|----|------|------|------|------|----------|
| `src-infobip` | Infobip | work | official_site | https://www.infobip.com/news |  |
| `src-sinch` | Sinch | work | official_site | https://www.sinch.com/newsroom/ |  |
| `src-twilio` | Twilio | work | official_site | https://www.twilio.com/en-us/changelog | 是 |
| `src-yunpian` | 云片 Yunpian | company | official_site | https://www.yunpian.com/ | 是 |

## 企朋生态 (`qipeng-ecosystem`)

YCloud、云片、SIMBOSS、集团及第三方/出海报道

| id | 名称 | tier | 类型 | 首页 | 重点关注 |
|----|------|------|------|------|----------|
| `src-qipeng` | 浙江企朋网络 | company | official_site | https://www.qipeng.com/ | 是 |
| `src-qipeng-group-media` | 企朋/YCloud 行业报道 | company | web_search | — | 是 |
| `src-qipeng-overseas` | 企朋/YCloud 海外业务 | company | web_search | https://www.ycloud.com/id/about-us | 是 |
| `src-simboss` | SIMBOSS | company | official_site | https://www.simboss.com/ |  |
| `src-ycloud` | YCloud | company | official_site | https://www.ycloud.com/ | 是 |
| `src-yunpian` | 云片 Yunpian | company | official_site | https://www.yunpian.com/ | 是 |

## 印尼 · AI 落地 (`regional-indonesia`)

限定域名媒体 + YCloud 印尼页；大模型/AI 产品落地

| id | 名称 | tier | 类型 | 首页 | 重点关注 |
|----|------|------|------|------|----------|
| `src-indonesia-ai-media` | 印尼 · AI/大模型落地（定向媒体） | work | web_search | — | 是 |
| `src-qipeng-overseas` | 企朋/YCloud 海外业务 | company | web_search | https://www.ycloud.com/id/about-us | 是 |
| `src-ycloud` | YCloud | company | official_site | https://www.ycloud.com/ | 是 |

## 墨西哥 · AI 落地 (`regional-mexico`)

限定域名媒体；墨西哥/拉美 AI 落地

| id | 名称 | tier | 类型 | 首页 | 重点关注 |
|----|------|------|------|------|----------|
| `src-mexico-ai-media` | 墨西哥 · AI/大模型落地（定向媒体） | work | web_search | — | 是 |

## 研究 · 趋势 (`research`)

arXiv 经策展、Stanford HAI 等（噪声较高）

| id | 名称 | tier | 类型 | 首页 | 重点关注 |
|----|------|------|------|------|----------|
| `src-arxiv-survey` | arXiv cs.AI / cs.CL（经策展） | work | rss | — |  |

**arXiv 策展（skill v3.0.5+）**：标题 `{主题}论文发布`；summary/body 含发布日期；若论文仅复述 ≥14 天前已上线产品则跳过。详见 `skills/intel-sync/references/arxiv-curate.md`。
| `src-stanford-hai` | Stanford HAI · AI Index | work | official_site | https://hai.stanford.edu/ai-index |  |
