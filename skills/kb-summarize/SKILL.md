---
name: onboarding-kb-summarize
description: 知识库条目 — 生成中文简介与检索标签
version: 1.0.1
author: onboarding-dashboard
platforms: [darwin, linux]
requires_tools: []
metadata:
  hermes:
    tags: [onboarding, knowledge, summarize]
---

# KB Summarize — 知识库简介 + 标签

> 单次任务：根据文档信息写**中文简介**和**标签**，供检索召回。**仅输出一行 JSON**，无 markdown、无解释。

## 输入（随 invocation 附带）

| 字段 | 说明 |
|------|------|
| `title` | 标题（常为飞书云文档/多维表格名） |
| `url` | 链接（可空） |
| `source_name` / `source_type` | 来源 |
| `body` | 正文片段（可能截断；多维表格可能仅有标题） |

## 输出（严格）

```json
{"description":"80~200字中文","tags":["…","…"]}
```

### 要求

1. `description`：说清文档讲什么、对谁有用（勿堆砌 URL）
2. `tags`：3~6 个短标签，便于浏览与 RAG
3. **直接在 assistant 回复里输出 JSON**，不要写 workspace 临时文件

## Critical Pitfalls

- **禁止** `execute_code`、shell、`rm`、写 `/home/hermes/workspace/*.json`
- **禁止** markdown 代码块或前后缀解释；**仅一行 JSON**
- 输入只有标题时：据标题推断文档用途即可，勿编造正文细节
