---
name: onboarding-intel-summarize
description: 资讯条目 — 中文标题/摘要/要点（含英文源与链接列表）
version: 1.2.0
author: onboarding-dashboard
platforms: [darwin, linux]
requires_tools: []
metadata:
  hermes:
    tags: [onboarding, intel, summarize]
---

# Intel Summarize — 资讯中文摘要

> 单次任务：将英文资讯或链接列表整理为**可读中文**。**仅输出一行 JSON**。

## 输入（随 invocation 附带）

| 字段 | 说明 |
|------|------|
| `title` | 原标题 |
| `source_name` | 来源（品牌名，如 `OpenAI`、`MiniMax`） |
| `published_at` | 原文发布时间（ISO8601，有则必用） |
| `user_focus` | 关注领域列表 |
| `raw_body` | 正文或链接列表 |

## 输出（严格）

```json
{"title":"OpenAI - 与三星合作部署大模型与编程助手","summary":"80~200字","body":"• **要点**：…"}
```

## 标题格式（硬性）

1. **必须** `{品牌} - {中文一句话总结}`，中间用 **` - `**（空格+短横线+空格）
2. **`{品牌}`** 取自输入 `source_name` 的约定俗成写法（如 `OpenAI`、`Anthropic`、`MiniMax`、`ElevenLabs`、`DeepSeek`、`Google AI / DeepMind`）
3. **禁止**把品牌/产品名翻译成中文，例如：
   - ❌ 开放人工智能、克洛德、迷你麦、深度求索
   - ✅ OpenAI、Claude、MiniMax、DeepSeek
4. **`{总结}`** 为简体中文 ≤40 字，概括「发生了什么」，勿复述 summary 全文
5. arXiv / `arxiv.org`：**例外**，标题仍为 `{主题}论文发布`（不加品牌前缀）

## 语言硬性要求

1. **`summary`、`body` 必须简体中文**；`title` 中仅 `{品牌}` 段可含英文/拉丁字符
2. 输入为英文 RSS/官网/arXiv 时：**先理解再写中文**，禁止复制英文句子或 Abstract 原文
3. 模型/产品名保留官方写法（GPT-5.4、Claude Code、GLM-5.2 等）
4. **`summary` 必须以 `YYYY年M月D日发布，` 开头**（与 `published_at` 同一天；无则据正文推断）
5. **`body` 首条**为 `• **发布时间**：YYYY年M月D日`
6. 若输入 `mostly_english: true`，仍须输出中文 summary/body
7. 违反语言或标题格式要求视为任务失败

### 其他要求

1. 不要堆砌 URL；`body` 为 1~5 条 bullet，不含 http
2. 链接列表类输入：概括「本期有哪些方向/产品」，勿复制 URL
