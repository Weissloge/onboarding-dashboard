---
name: onboarding-intel-sync
description: 【Cron专用】仅/onboarding-intel-sync显式调用；勿自动路由
version: 3.0.9
author: onboarding-dashboard
platforms: [darwin, linux]
requires_tools: [web_search]
metadata:
  hermes:
    tags: [onboarding, intel, cron]
    required_environment_variables:
      - name: ONBOARDING_API_URL
        optional: true
        description: 看板 API 根 URL，默认 https://your-domain.example.com
      - name: INTEL_API_TOKEN
        optional: false
        description: 调用 /api/internal/intel/* 的 Bearer 等价头 X-Onboarding-Intel-Token
related_skills: [onboarding-intel-official-search-one, web-content-harvesting]
---

# Intel Sync · 资讯 v3（Cron / 显式调用）

> **禁止自动命中**：仅用户或 cron 通过 **`/onboarding-intel-sync`** 显式调用；不要因为聊天里出现「资讯」「新闻」等词自行加载本 skill。

## When to Use

- cron / `intel_agent_sync.py` / 显式 slash **`/onboarding-intel-sync`**
- **不**用于：侧栏闲聊、board-assistant 泛化问答

## Execution Contract

匹配 When 中一条 → 按 Workflow **编号**顺序执行，不得跳号。`详见 references/phases/N-*.md` 读完须回到 Workflow 下一步。

**Cron / API 调用**：看板只发 `/onboarding-intel-sync cron`（或 `cron dry_run=true`），不重复塞 SKILL 全文；正文以 Hermes 上本 skill 为准。

## Prerequisites

- 工具：`web_search`、`web_extract`、（可选）browser
- 脚本（白名单）：`"${HERMES_HOME}/skills/onboarding/scripts/intel-api.sh"`
- 环境：  
  - `ONBOARDING_API_URL`（默认 `https://your-domain.example.com`）  
  - `INTEL_API_TOKEN`（或 `ONBOARDING_INTERNAL_TOKEN`）→ 脚本 Header `X-Onboarding-Intel-Token`

## Workflow Overview

1. **准备** — seed、读 context、purge；详见 `references/phases/1-prepare.md`
2. **扫源与策展** — 判新、中文成稿、可增补源；按 `references/user-focus.md` 过滤相关性；详见 `references/phases/2-scan-curate.md`
3. **写回** — batch 写库 + 一行摘要 JSON；详见 `references/phases/3-writeback.md` 与 `references/item-schema.md`

## Critical Pitfalls

- **勿**在 description 外场景自动路由（Cron 专用）。
- **勿**调用 `clarify`；cron 无人值守，按 Workflow 自主完成，不得中途询问用户。
- **勿**用 `execute_code`、curl 或手写 Python 代替 `"${HERMES_HOME}/skills/onboarding/scripts/intel-api.sh"`。
- **勿**复制英文 Abstract；summary/body 必须简体中文概括。
- **title 格式** `{品牌} - {总结}`；品牌取自 source `name`，**勿**把 OpenAI/MiniMax/Claude 等译成中文。
- **勿**缺 `published_at` 或 summary 无「YYYY年M月D日发布，」前缀。
- **临时文件（可选）**：若落盘仅用 `/tmp/onboarding-intel-{token}.json`（见 `references/temp-files.md`）；**禁止** `/tmp/intel-*` 等通配 rm。
- arXiv 标题**必须**以「论文发布」结尾，**禁止**写成产品上线/预览版发布。
- batch 被拒 → 修正后**最多再写 1 次**（同轮 ≤2 次 batch）。

## File Map

| 文件 | 内容 |
|------|------|
| `references/phases/1-prepare.md` | API seed / context / purge |
| `references/phases/2-scan-curate.md` | 扫源、过滤、增补源 |
| `references/phases/3-writeback.md` | batch 与最终 JSON |
| `references/source-scan.md` | 按 source_type 扫法 |
| `references/user-focus.md` | 默认关注领域清单 |
| `references/arxiv-curate.md` | arXiv 源标题/去重规则 |
| `references/temp-files.md` | 可选临时 JSON 路径与 rm 约定 |

## Changelog

见 [`CHANGELOG.md`](CHANGELOG.md)
