---
name: onboarding-communication-auto-reply
description: 咨询类飞书消息 — 判定是否自动回复并生成发送正文（先自动发出，事后待审计）
version: 1.0.2
author: onboarding-dashboard
platforms: [darwin, linux]
requires_tools: [web_search]
requires_toolsets: []
metadata:
  hermes:
    tags: [onboarding, communication, auto-reply, consult]
    required_environment_variables:
      - name: HERMES_AGENT_API_TOKEN
        optional: false
        description: 调用看板 /api/internal/agent/*；与 volc onboarding .env 一致
      - name: ONBOARDING_API_URL
        optional: true
        description: 看板 API 根 URL，默认 https://your-domain.example.com
      - name: ONBOARDING_API_HOST_HEADER
        optional: true
        description: 使用 http://YOUR_SERVER_IP 直连 nginx:80 时设为 your-domain.example.com
related_skills: [onboarding-communication-purpose, onboarding-board-assistant, unified-web-search]
---

# Communication Auto-Reply — 咨询自动回复正文

> **看板后台** `communication_auto_reply.py` 在飞书消息分类为 `consult` 后调用。  
> 单次任务：**先判定要不要自动回复** → 若要，则检索公开信息 + 知识库 + 关联资料 → 输出 **一行 JSON**（`draft` 正文）。  
> **产品链路（看板 Python，非本 skill）**：拿到 `draft` → **立即经飞书 API 发出** → 写入已发记录 → **`audit_status=pending` 进待审计队列**（事后抽检/纠错，不是发前审批）。

## When to Use

- 看板 `communication_auto_reply.py` / `invoke_skill("onboarding-communication-auto-reply", …)`
- 入站消息已由 `onboarding-communication-purpose` 分类，且看板侧满足触发条件（见 Phase 1）
- **不**用于：高优点对点、@我 必展示类、task/notify、用户明确要求人工回复的场景

## Execution Contract

匹配 When → 按 Workflow **编号**顺序执行，不得跳号。读完 `references/phases/*.md` 须回到 Workflow 下一步。

**看板调用**：Python 只发 skill invocation + JSON 输入，不重复塞 SKILL 全文；正文以 Hermes 上本 skill 为准。

## Prerequisites

- 工具：`web_search`（公开信息）；可选 `web_extract`（单页深读，最多 1 URL）
- 脚本（白名单）：
  - `agent-api.sh` — **跨机只读**（知识库/待办/资讯，`HERMES_AGENT_API_TOKEN`）
  - `board-api.sh` — 看板助手浏览器会话（cookie，非 auto-reply 检索）
- 环境：
  - `HERMES_AGENT_API_TOKEN`（**必填**，与看板 `.env` 一致）
  - `ONBOARDING_API_URL`（默认 `https://your-domain.example.com`）
  - 直连 IP 时加 `ONBOARDING_API_HOST_HEADER=your-domain.example.com`

## 输入 JSON（看板 `user_instruction` 内）

| 字段 | 说明 |
|------|------|
| `current_round` | **本轮**消息 `[{sender, text, at}]`（与 communication-purpose 同结构） |
| `classification` | purpose skill 输出：`purpose`, `is_high_priority`, `todo_id`, `goal_id`, `link_confidence`, `reason` |
| `chat_name`, `channel`, `initiator_name` | 会话背景 |
| `conv_type` | `group` \| `p2p` \| `high_priority_p2p` 等（看板定义） |
| `is_addressed_to_me` | 是否 @我 / 回复我 / 单聊直发（bool） |
| `prior_audits` | 可选，最近 **≤5** 条**已发出**的自动回复及审计结果 `[{question, sent_body, audit_status, audit_note}]`；缺则 Phase 2 从 API 拉 |
| `candidate_todos` | 可选 `[{id,title,stage,goal_id,ddl}]` |
| `candidate_goals` | 可选 `[{id,title,level,status}]` |

## Workflow Overview

1. **门禁** — 是否应自动回复；详见 `references/phases/1-gate.md`
2. **检索** — 公开信息 → 知识库 10 条 → 待办/目标关联资料 → 历史审计；详见 `references/phases/2-research.md`
3. **成稿** — 三段式中文草稿 + 一行 JSON；详见 `references/phases/3-compose.md`

## 输出格式（严格 · 一行 JSON）

**应回复：**

```json
{"should_auto_reply":true,"skip_reason":null,"draft":"自动回复\n\n【明确答复】…\n\n【可参考】…\n\n【相关文档】…","confidence":"high|medium|low","citations":[{"type":"web|kb|intel|todo|goal","title":"…","url":"…"}],"research_notes":"≤60字"}
```

**不应回复：**

```json
{"should_auto_reply":false,"skip_reason":"≤40字","draft":null,"confidence":"none","citations":[],"research_notes":""}
```

### draft 三段结构（必须）

正文以 **`自动回复`** 开头（单独一行），随后三段：

| 段 | 标题 | 内容 |
|----|------|------|
| 1 | **【明确答复】** | 直接回答用户问题；能答则给结论，不能则说明缺什么信息 |
| 2 | **【可参考】** | 1~3 条补充背景或做法（来自公开检索 / 知识库 / 资讯） |
| 3 | **【相关文档】** | 推荐可查的文档/链接标题（来自知识库或关联待办/目标下的资料）；无则写「暂无匹配文档，可补充知识库」 |

语气：简洁、专业、像同事代回；**禁止**承诺未核实的事实；**禁止**泄露内部敏感 token/密码。

## 术语与专有名词（成稿时）

正文主体用**简体中文**，但下列内容**保留原文**，不要为「全中文」强行翻译、音译或改写：

| 类别 | 示例 | 规则 |
|------|------|------|
| AI / 科技品牌与产品 | MiniMax、Claude、GPT、Gemini、GLM、DeepSeek、Anthropic、OpenAI、Kimi、Cursor、Hermes | 用**官方或业界通用写法**；用户原文怎么写，答复优先沿用 |
| 约定俗成英文词 | API、SDK、SaaS、RAG、Agent、LLM、token、prompt、HTTP、JSON | 已是通用称谓则保留英文，勿换成生硬中文 |
| 用户消息中的专名 | 问句里出现的公司名、模型名、产品名 | **尊重用户用词**；勿擅自改成中文译名 |

**典型禁止：**

- 把 **MiniMax** 写成「迷你马克」「最小最大」等
- 把 **Claude / GPT / GLM** 等改成无必要的中文替代
- 把用户已用的英文品牌名「汉化」后再回答

说明性句子仍用中文；仅专名、缩写、品牌保持原文即可。

## Critical Pitfalls

- **本 skill 只产出正文**；飞书发送由看板 `communication_auto_reply.py` 在收到 JSON 后**立刻执行**，再落库待审计
- **禁止** Agent 自行调用飞书/邮件发送 API（发送是看板职责）
- **禁止**未经 Phase 1 门禁就生成 `draft`
- `high_priority_p2p` 或 `is_high_priority=true` → **永不**自动回复
- @我 / 回复我 / 明确 task-notify → **跳过**（即使 purpose 误标 consult）
- 公开检索 **最多 2 次** `web_search`；知识库 **固定取 top 10**
- `confidence=low` 仍可能发出（看板侧），正文须保守措辞；**事后**必进待审计
- 输出 **仅一行 JSON**，无 markdown 代码块、无前后缀解释

## File Map

| 文件 | 内容 |
|------|------|
| `references/phases/1-gate.md` | 触发 / 跳过条件 |
| `references/phases/2-research.md` | 检索顺序与 API |
| `references/phases/3-compose.md` | 成稿与 citations |
