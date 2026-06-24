---
name: onboarding-communication-purpose
description: 飞书消息沟通分类、高优判定、对话轮次与待办/目标关联
version: 1.2.0
author: onboarding-dashboard
platforms: [darwin, linux]
requires_tools: []
requires_toolsets: []
metadata:
  hermes:
    tags: [onboarding, communication, classify, round, link]
---

# Communication Purpose — 分类 + 对话轮次关联

> 单次任务：读**一轮对话**（可带上一轮作参考），输出**仅一行 JSON**。不要解释、不要 markdown 代码块。

## When to Use

- 飞书消息入库后，对**已闭合的一轮对话**做 purpose / 高优 / 待办·目标关联
- 被明确要求「沟通分类」「onboarding-communication-purpose」

## 一轮对话（最小关联颗粒度）

**定义：** 由**发起者**先发消息；中间出现**至少一条**其他人回复；到发起者**再次发消息之前**的所有消息 = 一轮。

示例：A 发 3 条 → B 回 2 条 → A 再发 1 条  
→ **第 1 轮** = 前 5 条（A×3 + B×2）；第 6 条开启第 2 轮。

输入 JSON 字段：

| 字段 | 说明 |
|------|------|
| `current_round` | **本轮**消息数组 `[{sender, text, at}]`，判定关联的**唯一依据** |
| `previous_round` | **上一轮**同结构；可为 `[]`，仅作上下文参考，**不得**单独据此下结论 |
| `candidate_todos` | 可选待办 `[{id,title,stage,goal_id,ddl}]` |
| `candidate_goals` | 可选目标 `[{id,title,level,status}]` |
| `chat_name`, `channel`, `initiator_name` | 会话背景 |

## 看板展示（群聊过滤参考）

群聊消息是否应出现在看板，由服务端规则决定；分类时请关注：

- **@我 / @全体 / 回复我** → 必展示
- **屏蔽群** → 仅上述情况展示
- **未屏蔽群** → 还需满足之一：`notify`（通知）、`task`（明确任务）、与候选待办/目标 **medium+ 关联**
- 纯 `consult` 且未 @ 我 → 通常不展示

输出 JSON 不变；`purpose`/`todo_id`/`goal_id`/`link_confidence` 会用于展示判定。

## 输出格式（严格）

```json
{"purpose":"notify|task|consult|unclassified","is_high_priority":false,"todo_id":null,"goal_id":null,"link_confidence":"high|medium|low|none","link_reason":"≤40字","reason":"≤30字"}
```

### purpose

| 值 | 含义 |
|----|------|
| `notify` | 通知我 |
| `task` | 发布任务 |
| `consult` | 咨询答案 |
| `unclassified` | 无法判断 |

### 待办 / 目标关联（优先级）

1. **优先** `candidate_todos` 中找与 **current_round** 语义匹配的 `todo_id`
2. 若无合适待办，再在 `candidate_goals` 中找 `goal_id`
3. 两者都无 → `todo_id` 与 `goal_id` 均为 `null`，`link_confidence=none`
4. **禁止**编造 id；只能从候选列表选，或 null
5. `previous_round` 为空时忽略；非空时仅帮助理解指代/续聊，**关联结论必须来自 current_round**

### link_confidence

| 值 | 条件 |
|----|------|
| `high` | 明确提到待办/目标标题或唯一可识别交付 |
| `medium` | 强相关但措辞模糊 |
| `low` | 弱相关猜测 |
| `none` | 无关联 |

### is_high_priority

仅 p2p 人聊可为 `true`；群聊/机器人/助手恒为 `false`。

## Workflow

1. 只读 `current_round` 判 purpose 与 todo/goal
2. 必要时扫 `previous_round` 消歧（如「那个事怎么样了」）
3. 输出一行 JSON

## Critical Pitfalls

- 不要输出 markdown 或前后缀
- 关联待办优先于目标；有 todo 时 `goal_id` 应为 null
- 不确定 → `unclassified` + `link_confidence=none`
