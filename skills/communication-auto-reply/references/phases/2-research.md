# Phase 2 · 检索（公开 → 知识库 → 关联 → 历史审计）

读完本页 → 回到 SKILL Workflow **步骤 3**。

## API 入口（Hermes agent 只读 · 跨机 token）

**禁止**用无 token 的 `board-api.sh` 搜知识库（看板会 401）。一律：

```bash
bash "${HERMES_HOME}/skills/onboarding/scripts/agent-api.sh" METHOD /api/internal/agent/…
```

环境（bandwagon `data/.env`）：

- `HERMES_AGENT_API_TOKEN` — 与看板 `.env` 一致
- `ONBOARDING_API_URL` — 默认 `https://your-domain.example.com`；或 `http://YOUR_SERVER_IP` + `ONBOARDING_API_HOST_HEADER=your-domain.example.com`（volc **未开放 8000**，走 nginx:80）

## 2.1 公开信息（Agent 自管）

1. 根据 `user_question` 构造 **1~2 条** 精准中文/中英 `web_search` 查询
2. 优先：产品官方文档、行业公开资料、通用技术问答
3. **禁止**超过 2 次 search；无结果时在 `research_notes` 记录，不编造
4. 若某条结果 URL 需深读且 search snippet 不够 → **最多 1 次** `web_extract`

## 2.2 知识库（固定 10 条）

```bash
bash "${HERMES_HOME}/skills/onboarding/scripts/agent-api.sh" GET "/api/internal/agent/knowledge/search?q=URL编码后的关键词&limit=10"
```

- 关键词：从 `user_question` 抽 2~4 个核心词（中文优先）
- **必须**阅读返回 top 10（或 API 实际条数）的 `title` / `description` / 摘要字段
- 写入 mental list `kb_hits`，供 citations `type=kb`

## 2.3 待办 / 目标关联资料（仅当有关联时）

当 `classification.todo_id` 或 `classification.goal_id` 非 null，或 `link_confidence` 为 medium/high：

### 2.3a 拉取关联实体

```bash
# 有 todo_id 时（将 {id} 换为真实 id）
bash …/agent-api.sh GET /api/internal/agent/todos/{id}

# 仅有 goal_id 时
bash …/agent-api.sh GET /api/internal/agent/goals/{id}
```

### 2.3b 关联资讯

```bash
bash …/agent-api.sh GET /api/internal/agent/intel
```

从列表中筛选与 **待办/目标标题** 或 `user_question` 语义相关的条目（最多 **5** 条），读 `title` / `summary`。

### 2.3c 关联知识库（二次检索）

用待办/目标 **title** 再搜一次知识库（仍 `limit=10`），与 2.2 结果 **去重** 合并。

## 2.4 历史自动回复审计（已发出 + 审计结论）

**优先**用输入 `prior_audits`；若为空或不足 3 条：

```bash
bash …/agent-api.sh GET "/api/internal/agent/communications?auto_reply=1&limit=5"
```

（看板若尚未实现 query 参数，则仅依赖 `prior_audits`。）

对每条**已发出**的历史记录关注：

| 字段 | 用途 |
|------|------|
| `audit_status` | `approved` 学语气与结构；`rejected` / `edited` / `needs_follow_up` 看 `audit_note`，避免重复错误 |
| `sent_body` / 实际发出正文 | 类似问题如何表述（不是未发送的 draft） |
| `question` 摘要 | 避免与当前问题矛盾的旧结论 |

> 待审计队列里是「**发完之后**等人看」；生成新回复时参考的是**已发 + 已审计**样本。

## 2.5 检索汇总

进入 Phase 3 前，mental 汇总：

- `web_facts`：公开检索要点（≤5 bullet）
- `kb_hits`：知识库命中（≤10）
- `intel_hits`：关联资讯（≤5，可无）
- `link_context`：关联待办/目标一句话背景（可无）
- `audit_lessons`：从历史审计学到的 1~2 条约束（可无）

**禁止**在资料不足时编造链接或文档名；citations 只列真实返回的 title/url。
