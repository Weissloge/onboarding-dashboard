# Phase 1 · 门禁（是否自动回复）

读完本页 → 回到 SKILL Workflow **步骤 2** 或 **直接步骤 3 输出 skip JSON**。

## 必须同时满足（才 `should_auto_reply=true`）

| # | 条件 | 依据字段 |
|---|------|----------|
| 1 | 消息类型为 **咨询** | `classification.purpose == "consult"` |
| 2 | **非**高优 | `classification.is_high_priority == false` |
| 3 | **非**高优点对点 | `conv_type != "high_priority_p2p"` |
| 4 | **不重要**入站（看板已筛一层，Agent 再确认） | `is_addressed_to_me == false`；且非 @全体 |
| 5 | 本轮有 **可回答的问题** | 从 `current_round` 提取问句/求助，非纯寒暄、表情、「收到」 |
| 6 | 非敏感禁区 | 不含薪资/合同违约/法律诉讼/人事处分等需人工口径的内容 |

## 一律跳过（`should_auto_reply=false`）

| 情况 | `skip_reason` 示例 |
|------|-------------------|
| `purpose` 为 notify / task / unclassified | `非咨询类` |
| 高优或 `high_priority_p2p` | `高优消息需人工` |
| @我 / 回复我 / 单聊必答 | `已@我需人工` |
| 本轮无实质问题 | `无明确问题` |
| 对方已在同轮得到人工回复 | `已有回复` |
| 敏感话题 | `敏感话题` |

## 判定步骤

1. 读 `classification` + `conv_type` + `is_addressed_to_me`
2. 从 `current_round` **最后一条非我消息**提取用户意图（问什么、要什么）
3. 任一跳过条件命中 → 输出 skip JSON，**不进入 Phase 2**
4. 全部通过 → 进入 Phase 2，记下 `user_question`（≤120 字摘要）
