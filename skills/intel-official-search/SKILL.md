---
name: onboarding-intel-official-search
description: 工作看板 Path A — 并行 web_search 补扫无 RSS 源，近 N 日重大新闻（N=INTEL_RETENTION_DAYS，默认 7）
version: 2.0.0
author: onboarding-dashboard
platforms: [darwin, linux]
requires_tools: [web_search, web_extract, terminal]
metadata:
  hermes:
    tags: [onboarding, intel, llm, news, parallel]
related_skills: [onboarding-intel-official-search-one, onboarding-intel-sync, unified-web-search]
---

# Intel Official Search — 官网并行补扫（Path A）

> **看板 cron / 手动同步** 调用。对 **无 RSS** 源，**并行**检索近 **N** 日重大新闻（N 由 `retention_days` 传入，默认 7），合并后入库。

## When to Use

- `INTEL_AGENT_SEARCH=1`（默认开启）
- RSS 抓取（Path B）无法覆盖的源：Anthropic、Mistral、Meta AI、xAI、DeepSeek、Claude 产品页
- B 站周报近 3 天无新期，仍需工作·行业资讯

## 架构（Orchestrator + 并行 Worker）

```
┌─────────────────────────────────────────────────────────┐
│  onboarding-intel-official-search（本 Skill · Orchestrator）        │
│  读 sources → 分组 → 调度并行 Worker → 合并 → 输出 JSON   │
└─────────────────────────────────────────────────────────┘
         │ parallel                    │ parallel
         ▼                             ▼
   Worker: Anthropic              Worker: Mistral
   (search-one-source)            (search-one-source)
         │                             │
         └──────────┬──────────────────┘
                    ▼
              Merge + Dedupe
              （按 external_id）
                    ▼
              一行 JSON → 看板入库
```

**看板实现**：Python `intel_agent_search.py` 对每个源 **独立 Hermes session 并行** 调用 `onboarding-intel-official-search-one` Worker；本 Skill 供 Agent 手动编排或调试时参考。

## 执行流程（Orchestrator 须遵守）

### Phase 0 — 读输入

| 字段 | 说明 |
|------|------|
| `search_sources` | 无 RSS 源列表 `[{id,name,homepage,domains,search_queries,priority}]` |
| `user_focus` | 如 `["人工智能","大模型","Agent","MCP"]` |
| `retention_days` | 默认 **7**（与 `INTEL_RETENTION_DAYS` 一致） |
| `existing_external_ids` | 去重 |
| `parallelism` | 建议 **4**（同时跑的 Worker 数） |

### Phase 1 — 规划（不搜索）

对每个 `search_sources` 条目确认：

- `search_queries` 至少 1 条
- `priority≤2` 必扫；`priority≥3` 可选
- 已在 `existing_external_ids` 的 URL **跳过**

### Phase 2 — 并行搜索（关键）

**同时**对所有待扫源启动 Worker，**禁止**串行「搜完 A 再搜 B」：

1. 将源按 `parallelism` 分批；批内 **并行** 调用 `onboarding-intel-official-search-one`
2. 每个 Worker：按 **`search-one-source` 三级瀑布**（web_search → web_extract → browser），单源目标 ≤120 秒
3. 批与批之间仅等待该批 **最慢** Worker（墙钟 ≈ max(单源耗时)，非 sum）

推荐并行度：

| 源数 | parallelism |
|------|-------------|
| ≤4   | 4           |
| 5~8  | 4           |
| >8   | 4（分批）   |

### Phase 3 — 合并

1. 收集各 Worker 的 `items`（每源 0~1 条）
2. 按 `external_id` 去重
3. 同一事件多源报道 → **保留 source_name 最权威** 的一条
4. 总数上限 **8** 条；超出按 `priority` 低 → 高截断

### Phase 4 — 输出

严格 **一行 JSON**：

```json
{"items":[...],"skipped":3,"parallelism":4,"workers":6,"notes":"6源并行；Anthropic/xAI有更新，Mistral/Meta/DeepSeek近3天无重大发布"}
```

## 无 RSS 源与默认搜索词

| source_id | 名称 | search_queries（Worker 任选） |
|-----------|------|-------------------------------|
| src-anthropic | Anthropic | `Anthropic Claude news site:anthropic.com`, `Anthropic model release last 3 days` |
| src-claude | Claude 产品 | `Claude blog announcement site:claude.com`, `Claude Code Agent update` |
| src-mistral | Mistral | `Mistral AI announcement site:mistral.ai`, `Mistral model release 2026` |
| src-meta-ai | Meta AI | `Meta AI Llama release site:ai.meta.com`, `Meta Llama announcement last week` |
| src-xai | xAI | `xAI Grok announcement site:x.ai`, `Grok model API update` |
| src-deepseek | DeepSeek | `DeepSeek model release site:deepseek.com`, `DeepSeek V3 R1 announcement` |

## 过滤原则

| 保留 | 丢弃 |
|------|------|
| 新模型 / Agent / MCP / 重大产品 | 股价、八卦、人事变动 |
| 近 3 天发布 | 旧闻转载 |
| 与用户 focus 相关 | 纯营销通稿 |

## 与 Path B（RSS）的分工

| Path | 负责源 | 方式 |
|------|--------|------|
| **B** | OpenAI、Google、DeepMind、HF、arXiv | `intel_feeds.py` 脚本 RSS |
| **A** | 无 RSS 源（含公司 tier） | 本 Skill 并行 Worker；web_search 失败则 web_extract，再则 browser |

两者结果在 `onboarding-intel-sync` 阶段合并策展，**不重复扫**已有 RSS 的源。

## 故障处理

| 现象 | 处理 |
|------|------|
| 单 Worker 超时 | 该源 `items:[]`，notes 含已尝试的 fetch_tried |
| web_search 无结果 | 自动降级 web_extract → browser（见 search-one-source） |
| 三档皆无结果 | `items:[]`, notes 说明各档尝试情况 |
