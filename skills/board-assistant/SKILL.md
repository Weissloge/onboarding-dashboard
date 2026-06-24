---
name: onboarding-board-assistant
description: 工作看板 AI 助手 — 读/写目标、待办、沟通、资讯、知识库（经看板 REST API）
version: 1.0.0
author: onboarding-dashboard
platforms: [darwin, linux]
requires_tools: [terminal]
metadata:
  hermes:
    tags: [onboarding, assistant, board, todos, goals]
---

# Board Assistant — 工作看板操作

> 用户从看板右侧 **AI工作助手** 发起。你负责理解意图，通过 **看板 REST API** 读取或修改数据；不确定时先只读确认，写操作需明确用户意图。

## API 基址

环境变量 `ONBOARDING_API_URL`（默认 `http://127.0.0.1:8000`），可选 `ONBOARDING_API_COOKIE`。

## 脚本（唯一允许的 shell 入口）

**禁止**自行拼 `curl`、`bash -c`、`execute_code` 或其它 shell。所有看板 API 调用 **必须** 经：

```bash
bash "${HERMES_HOME}/skills/onboarding/scripts/board-api.sh" METHOD /api/path [JSON_BODY]
```

示例：

```bash
bash "${HERMES_HOME}/skills/onboarding/scripts/board-api.sh" GET /api/todos
bash "${HERMES_HOME}/skills/onboarding/scripts/board-api.sh" POST /api/todos '{"title":"跟进合同","stage":"todo"}'
```

Hermes 侧脚本路径：`data/skills/onboarding/scripts/board-api.sh`。

## 常用端点

| 操作 | 方法 | 路径 |
|------|------|------|
| 列目标 | GET | `/api/goals` |
| 列待办 | GET | `/api/todos` |
| 新建待办 | POST | `/api/todos` JSON `{title, goal_id?, stage?, priority?, ddl?, domain?}` |
| 改待办 | PATCH | `/api/todos/{id}` |
| 删待办 | DELETE | `/api/todos/{id}` |
| 沟通列表 | GET | `/api/communications` |
| 资讯列表 | GET | `/api/intel` |
| 知识库搜索 | GET | `/api/knowledge/search?q=` |

## 输出

- **对话式回答**：用简洁中文总结 API 结果，给出下一步建议。
- **无需 JSON 信封**，除非用户明确要求结构化导出。
- 写操作前用一句话确认将要改什么（标题/id）。

## Critical Pitfalls

- 不要编造 id；先从 GET 列表取真实 id。
- 不要调用飞书/邮件发送；看板助手只做看板数据。
- 资讯「重新分类」请让用户去资讯页操作，或说明需触发 `/onboarding-intel-sync` 同步任务（非本 skill 直接改库）。
