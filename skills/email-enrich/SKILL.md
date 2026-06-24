---
name: onboarding-email-enrich
description: 邮件摘要与目的分类（通知/询问/营销/任务/其他）
version: 1.0.0
author: onboarding-dashboard
platforms: [darwin, linux]
requires_tools: []
requires_toolsets: []
metadata:
  hermes:
    tags: [onboarding, email, summary, classify]
---

# Email Enrich — 摘要 + 目的分类

> 单次任务：读一封邮件的主题与正文片段，输出**仅一行 JSON**。不要解释、不要 markdown 代码块。

## 输入 JSON

| 字段 | 说明 |
|------|------|
| `subject` | 邮件主题 |
| `body` | 正文片段（可能截断） |
| `sender_name` | 发件人显示名 |
| `sender_email` | 发件人邮箱 |

## 输出格式（严格）

```json
{"purpose":"notify|consult|marketing|task|unclassified","summary":"≤120字中文摘要"}
```

### purpose（邮件目的）

| 值 | 含义 | 示例 |
|----|------|------|
| `notify` | 通知 | 系统提醒、账单、审批结果、验证码、物流 |
| `consult` | 询问 | 对方提问、需要你回复意见或确认 |
| `marketing` | 营销 | 促销、广告、Newsletter、优惠券、退订类 |
| `task` | 任务 | 明确指派工作、待办、截止日期、交付要求 |
| `unclassified` | 其他 | 无法归入以上四类 |

### summary

- 用中文概括邮件**核心信息**（谁、什么事、是否需要行动）
- 不要重复主题全文；可略提主题关键词
- 120 字以内，不要换行
