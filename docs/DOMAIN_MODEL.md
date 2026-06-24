# 工作看板 — 领域模型与概念规范

> **维护要求：** 每次新增/修改 API 字段、前端枚举、飞书同步逻辑或 UI 概念时，**必须先更新本文**，再改代码。发布前对照 [ACCEPTANCE.md](./ACCEPTANCE.md) 与 [CHANGELOG.md](../CHANGELOG.md)。

---

## 一、核心实体关系（ER）

```mermaid
erDiagram
    GOAL ||--o{ GOAL : "parent_goal_id"
    GOAL ||--o{ TODO : "goal_id (optional)"
    COMMUNICATION }o--|| CHANNEL : "channel tag"
    COMMUNICATION }o--o| CONVERSATION_ROUND : "conversation_round_id"
    COMMUNICATION }o--o| TODO : "todo_id optional"
    COMMUNICATION }o--o| GOAL : "goal_id optional"
    CONVERSATION_ROUND }o--o| TODO : "todo_id optional"
    CONVERSATION_ROUND }o--o| GOAL : "goal_id optional"
    CONVERSATION_ROUND }o--o| CONVERSATION_ROUND : "prev_round_id"

    GOAL {
        text id PK
        text title
        text level "quarterly|monthly|short_term"
        text status "active|done|abandoned"
        text parent_goal_id FK
        text description
    }

    TODO {
        text id PK
        text title
        text domain "work|life|learning"
        text stage "pending|active|done|blocked|abandoned"
        text priority "low|medium|high|urgent"
        text ddl "YYYY-MM-DD or YYYY-MM-DD HH:mm"
        text goal_id FK
        text source "manual|feishu|feishu_task"
        text feishu_event_id
        text feishu_calendar_id
        text feishu_task_guid
    }

    COMMUNICATION {
        text id PK
        text channel "feishu|…"
        text conv_type "high_priority_p2p|p2p|group"
        text purpose "notify|task|consult|unclassified|marketing"
        text read_status "read|unread"
        text reply_status "replied|unreplied"
        text title
        text body
        text sender_name
        text chat_id
        text external_message_id UK
        int is_high_priority
        text received_at
    }

    CONVERSATION_ROUND {
        text id PK
        text chat_id
        text initiator_sender_id
        text status "open|closed"
        int has_other_reply
        text purpose
        text todo_id FK
        text goal_id FK
        text prev_round_id FK
        text link_confidence
    }
```

**层级语义：**

| 关系 | 说明 |
|------|------|
| 目标 → 子目标 | `parent_goal_id`，季度 ⊃ 月度 ⊃ **短期** |
| 目标 → 待办 | 1:N，可选关联；未关联时归入「未分组」 |
| **短期目标** | 原「行动项」粒度，用 `level=short_term` 表达，不再单独建 Action 表 |
| 待办 ↔ 飞书 | 见第四节 |

---

## 二、实体属性字典

### 2.1 目标（Goal）

| 字段 | 类型 | 合法值 | UI 名称 | 说明 |
|------|------|--------|---------|------|
| `id` | string | `g*` / uuid | — | 主键 |
| `title` | string | — | 标题 | |
| `level` | enum | `quarterly`, `monthly`, `short_term` | 季度/月度/短期 | 层级，不可混用为 status |
| `status` | enum | `active`, `done`, `abandoned` | 状态 | **字段名是 status** |
| `parent_goal_id` | string? | 目标 id | 父目标 | 创建/编辑时可选；季度目标不可设父级 |
| `description` | string | — | **详情** | 最多 500 字；UI 仅悬浮可见 |

**编辑层级（v1.7.2+）：** PATCH 支持 `parent_goal_id`（月度/短期）、`child_goal_ids[]`（季度/月度，多选直接子目标）。创建 POST 同样支持。

**API：** `GET/POST /api/goals`，`PATCH/DELETE /api/goals/{id}`

### 2.2 待办（Todo）

| 字段 | 类型 | 合法值 | UI 名称 | 说明 |
|------|------|--------|---------|------|
| `id` | string | `t*` / `fs_*` / `ft_*` | — | 主键；飞书日历/任务同步用 `fs_{sha256[:16]}` / `ft_{sha256[:16]}` |
| `title` | string | — | 标题 | |
| `domain` | enum | `work`, `life`, `learning` | **分类** | API 校验；`personal` 归并为 `life` |
| `stage` | enum | `pending`, `active`, `done`, `blocked`, `abandoned` | **状态** | **字段名是 stage** |
| `priority` | enum | `low`, `medium`, `high`, `urgent` | 优先级 | 列表按 urgent→low 排序 |
| `ddl` | string? | `YYYY-MM-DD` 或 `YYYY-MM-DD HH:mm` | 截止日期 | 无具体时间 UI 显示「全天」 |
| `goal_id` | string? | 目标 id | 关联目标 | 编辑/新建弹窗底部 |
| `note` | string | — | **详情** | 最多 500 字；UI 仅悬浮可见；同步飞书日程 description |
| `source` | enum | `manual`, `feishu`, `feishu_task` | — | 同步来源 |
| `feishu_event_id` | string | 飞书日程 id | — | 日历同步 |
| `feishu_calendar_id` | string | 飞书日历 id | — | PATCH/DELETE 日程用 |
| `feishu_task_guid` | string | 飞书任务 guid | — | 任务同步 |

**API：** `GET/POST /api/todos`，`PATCH/DELETE /api/todos/{id}`

### 2.3 沟通（Communication）

| 字段 | 类型 | 合法值 | UI 名称 | 说明 |
|------|------|--------|---------|------|
| `id` | string | `c*` / uuid | — | 主键 |
| `channel` | enum | `feishu`, `email` | **渠道** | 来源渠道标签 |
| `conv_type` | enum | `high_priority_p2p`, `p2p`, `group` | Tab | 高优点对点 / 普通点对点 / 群聊及其它 |
| `purpose` | enum | `notify`, `task`, `consult`, `unclassified`, `marketing` | **沟通目的** | Hermes skill 分类，可手动改；`marketing` 主要用于邮件 |
| `read_status` | enum | `read`, `unread` | 已读 | 邮件 PATCH 会推 IMAP；飞书不可 PATCH |
| `read_sync_status` | enum | `synced`, `failed`, `` | 已读同步 | 邮件专用 |
| `read_sync_error` | string | — | 同步失败信息 | |
| `read_synced_at` | string | ISO | 上次同步时间 | |
| `reply_status` | enum | `replied`, `unreplied` | 已回复 | 客观状态，不可手动 PATCH |
| `reply_body` | string | — | **我的回复** | 卡片第二行 inline 展示；最多 2000 字 |
| `reply_is_auto` | bool | 0/1 | 自动回复 | 为真时 UI 前缀 **【自动回复】** |
| `title` | string | — | 标题 | 消息摘要；邮件主题为 `【】` 内文案 |
| `body` | string | — | 正文 | 悬浮可见 |
| `sender_name` | string | — | 发送者 | 群聊正文行前缀；通知号标题主体 |
| `sender_type` | enum | `user`, `app` | — | `app` = 通知号/机器人消息 |
| `chat_name` | string | — | 会话 | |
| `received_at` | ISO datetime | — | 时间 | |
| `is_high_priority` | bool | 0/1 | 高优 | 仅 p2p 人聊有效 |
| `external_message_id` | string | 飞书 message_id | — | 去重 |
| `board_visible` | bool | 0/1 | — | 0=不展示；用户「移出看板」或自动过滤 |
| `hidden_reason` | string | `user_dismiss` / `group_muted` / `auto_irrelevant` | — | 隐藏原因 |
| `msg_type` | string | text/interactive/post/… | — | 飞书消息类型；卡片可读化 |
| `mentions_me` | bool | 0/1 | @我 | |
| `mentions_all` | bool | 0/1 | @全体 | |
| `quotes_me` | bool | 0/1 | 回复我 | |

**群屏蔽（v1.7.5）：** 表 `communication_chat_settings(chat_id, muted)`；`PATCH /api/communications/chat-settings/{chat_id}`

**看板展示规则（群聊，v1.7.50）：**

| 条件 | 展示 |
|------|------|
| 点对点 | 默认展示（除非用户移出） |
| @我 / @全体成员 / 回复我 | 展示 |
| 群已屏蔽（看板屏蔽 **或** 飞书免打扰） | **仅** @/回复 |
| 未屏蔽群 | 上述 **或** 大模型 **high** 强关联待办/目标 |
| 用户「移出看板」 | 永久隐藏（`hidden_reason=user_dismiss`） |

**API：** 列表默认 `board_visible=1`；`POST /api/communications/recompute-visibility`

**邮件（channel=email，v1.7.31）：**

| 字段 | 说明 |
|------|------|
| `sender_email` | 发件人地址 |
| `to_me` | 收件人含我 |
| `in_spam` | 是否在垃圾箱（同步仅 INBOX，默认 0） |
| `ai_summary` | Agent/规则生成的正文摘要（展示在 `【主题】` 后） |
| `mailbox_provider` | 收件箱提供商：`qq` / `gmail` / `google` / `feishu` / `outlook` / `other` |
| `mailbox_address` | 本邮箱地址（如 `your-qq@example.com`） |
| `open_url` | 双击卡片跳转 URL（QQ 邮箱 / Gmail 搜索 / mailto） |

**邮件目的（UI 文案）：** 通知 / 询问 / 营销 / 任务 / 其他（比飞书 IM 多 **营销**）。

**邮件 Tab 过滤：** 近 2 天 + `to_me` + 未读 + 未回复 + 非垃圾箱；`GET ?email_inbox=true`  
**同步：** `POST /api/sync/email` 或 cron `scripts/email_sync.py`（09:00–21:00 每 30 分钟）  
**Enrichment：** `email_classifier.py` + `skills/email-enrich/SKILL.md`（Hermes 不可用时规则兜底）

| 字段 | 合法值 | 说明 |
|------|--------|------|
| `auto_reply_flag` | `none`, `eligible`, `skipped` | 是否纳入自动回复管线（配置+规则判定） |
| `audit_status` | `none`, `pending`, `approved`, `rejected`, `sent` | 人工审计状态 |
| `auto_reply_draft` | string | Hermes 生成的回复草稿（审计前不发送） |
| `audit_note` | string | 审计备注 |

**策略配置（只读 API）：** `GET /api/communications/auto-reply/config`  
环境变量：`COMM_AUTO_REPLY_ENABLED=1` 开启；`COMM_AUTO_REPLY_DRY_RUN=1` 联调（跑 skill 不发飞书）。

**Skill：** Hermes `onboarding-communication-auto-reply` v1.0.2+（bandwagon）；看板 `communication_auto_reply.py`（v1.7.117+）  
**链路：** 分类 consult → `run_headless_skill` → 飞书发出 → `audit_status=pending`（先发出，再待审计）  
**成稿约定：** 正文主体中文；品牌/产品名与通用英文术语（如 MiniMax、Claude、API）保留原文，不强行汉化（见 skill `references/phases/3-compose.md`）。

**卡片 UI（v1.7.26，详见 [`COMMUNICATION.md`](./COMMUNICATION.md)）：**

| 行 | 内容 |
|----|------|
| ① 标题 | 人/群/号/邮箱 · 时间（大字） |
| ② 正文 | 对方消息 |
| ③ 回复 | 我的回复 / 【自动回复】 / **未回复** chip |
| ④ 标签 | **分色 purpose** → 已读 → 其余 |

**分栏：** 未读·未回复 / 已读·未回复 / 已回复（手动回复必已读）  
**审计：** 点对点 Tab 内待审计/已审计纵向全宽网格，可拖放。

**Tab 语义：**

| conv_type | 包含 |
|-----------|------|
| `high_priority_p2p` | 高优先级点对点人聊 |
| `p2p` | 普通点对点人聊 |
| `group` | 群聊、公众号、通知助手、机器人等 |

**默认列表过滤：** 近 2 天 **或** 未读 **或** 未回复 **或** 待审计（`audit_status=pending`）

**分类：** 一轮对话闭合后，经 `communication_rounds` + Hermes `communication-purpose` skill（v1.1+）做 purpose / 高优 / **待办·目标关联**；规则兜底。`previous_round` 仅作上下文。

**一轮对话定义：** 发起者首条 → 他人回复 → 至发起者再次发消息前（例：A×3+B×2 = 一轮，下一条 A 开启新轮）。

**关联字段（communications + conversation_rounds）：**

| 字段 | 说明 |
|------|------|
| `conversation_round_id` | 所属对话轮次 |
| `todo_id` | 优先关联待办 |
| `goal_id` | 无待办时关联目标 |
| `link_confidence` | high / medium / low / none |

**API：** `GET /api/communications?…`，`GET /api/communications/auto-reply/config`，`PATCH /api/communications/{id}`（含 `todo_id`/`goal_id`），`POST /api/sync/feishu-im`  
**IM 拉取：** `list_messages` 的 `start_time`/`end_time` 为**秒级** Unix 时间戳（非毫秒）；默认近 7 天。

### 2.4 对话轮次（ConversationRound）

| 字段 | 类型 | 合法值 | 说明 |
|------|------|--------|------|
| `id` | string | `r*` | 主键 |
| `chat_id` | string | — | 飞书会话 id |
| `initiator_sender_id` | string | — | 本轮发起者 |
| `status` | enum | `open`, `closed` | 是否已闭合 |
| `has_other_reply` | bool | 0/1 | 是否有他人回复 |
| `purpose` | enum | 同 Communication | 闭合后分类写入 |
| `todo_id` / `goal_id` | string? | — | 轮次级关联（待办优先） |
| `prev_round_id` | string? | 上一轮 id | 供 skill 上下文 |
| `link_confidence` | enum | high/medium/low/none | 关联置信度 |

**切分规则：** 见 §2.3「一轮对话定义」。模块：`communication_rounds.py`。

---

## 三、已知概念混用与规范

### 3.1 同一 UI 词「状态」，不同字段名 ⚠️

| 实体 | 后端字段 | 枚举 |
|------|----------|------|
| 目标 | **`status`** | active / done / abandoned |
| 待办 | **`stage`** | pending / active / done / blocked / abandoned |

**规范：** API 层严格区分字段名；UI 可统称「状态」。

### 3.2 待办「分类」domain

| 规范值 | UI |
|--------|-----|
| `work` | 工作 |
| `life` | 生活 |
| `learning` | 学习 |

- 历史 `personal` 启动时迁移为 `life`；API 拒绝其它值。

### 3.3 `active` vs `in_progress`

- DB/API 仅 `active`；前端 `getStageLabel` 兼容读取 `in_progress`。

### 3.4 静态模块的「状态」

- **产出（`#output`）**：仍为静态 demo；接 API 后见 [`OUTPUT.md`](./OUTPUT.md)。`status` 为产出专用枚举，**不得**接入 Goal/Todo API。
- **知识库（v1.7.58+）**：**已接 API**（`kb_items`）；见 [`KNOWLEDGE.md`](./KNOWLEDGE.md)。
- 沟通（v1.7.0+）、资讯（v1.7.41+）已接 API。

### 3.4b 知识库（`kb_items`）

| 字段 | 说明 |
|------|------|
| `id` | `k*` |
| `source_type` | intel / feishu_doc / output / shared / manual |
| `external_id` | 去重，如 `feishu:drive:{token}`、`intel:{id}` |
| `description` / `tags` | RAG 文本；主观可 PATCH |
| `feishu_modified_at` | 飞书增量水位 |
| `feishu_export_token` | 反向同步 docx id |

客观/主观 PATCH 规则见 `knowledge_client.kb_editable_fields()`。

### 3.4c 资讯（`intel_items`）

见 [`INTEL.md`](./INTEL.md)。`tier` 展示顺序：**work → company → life**。

### 3.5 UI 术语

| 概念 | 统一 UI 词 | 字段 / 说明 |
|------|-----------|------|
| 待办生命周期 | 状态 | `stage` |
| 待办领域 | 分类 | `domain` |
| 目标生命周期 | 状态 | `status` |
| 侧栏 Chat | **AI工作助手** | 产品名；`section.ai` 贴纸；Demo / API 可配置 |

### 3.6 沟通 vs 待办/目标

| 概念 | 字段 | 说明 |
|------|------|------|
| 沟通已读 | `read_status` | 与待办 `stage` 无关 |
| 沟通已回复 | `reply_status` | 客观状态；同步 / 审计 / 实际回复写入，不可 PATCH |
| 关联待办 | `todo_id` | 轮次分类或 PATCH；优先于 goal |
| 关联目标 | `goal_id` | 无 todo 时使用 |
| 对话轮次 | `conversation_round_id` | 见 §2.4 |

---

## 四、飞书同步与 source

| source | 拉取 | 看板 → 飞书 |
|--------|------|-------------|
| `manual` | — | 有 ddl：创建/更新**主日历**事件 |
| `feishu` | 标题、ddl | 编辑 title/ddl：**回写**原日历；cron 拉取时**飞书覆盖**看板 |
| `feishu_task` | 标题、ddl、完成态 | `stage=done`↔`active`：**任务**完成/重开 |

**日历行为（v1.5.0+，删/迁规则 v1.7.54）：**

| 操作 | 行为 |
|------|------|
| POST/PATCH 待办（有 ddl，未 done/abandoned） | 创建或 PATCH 飞书日程（**个人主日历**） |
| stage→**abandoned** | **删除**关联飞书日程（按 `feishu_calendar_id`，含历史 Agent 日历），清空 `feishu_event_id` |
| stage→**done** | **不删** 飞书日程；`feishu_event_id` 保留，日历上仍可看到该安排 |
| DELETE 待办 | 同步删除飞书日程（按 `feishu_calendar_id`；含东马/Agent 日历）+ 写入 exclusion |
| 遗留孤儿日程 | `python3 scripts/feishu_purge_orphan_events.py --apply`（东马等 Agent 日历；无看板对应则删） |
| 看板有待办但仍在 Agent 日历 | purge `--apply` 或 `python3 scripts/feishu_migrate_agent_events_to_personal.py --apply` → **从 Agent 删、确保在个人日历** |
| 日历拉取 | 仅 **个人主日历**；**已结束**日程不新建待办，且写入 exclusion 不再拉回 |
| 日历写入 | **新建**待办日程 → **仅个人主日历**（`FEISHU_PERSONAL_CALENDAR_ID` 可覆盖）；不再写入 Agent 日历 |
| 看板删除后 | 写入 `feishu_sync_exclusions`，同步不再重建该日程/任务 |
| manual 已推送日程后在飞书改 | **不回拉**（pull 仅 `source=feishu`） |

**删除日程用哪种 Token（v1.7.54）：**

| 日程所在日历 | 创建者 | 删除身份 | 说明 |
|--------------|--------|----------|------|
| 个人主日历（用户） | 用户 OAuth | **user_access_token** | 用户为 owner |
| 东马/冬马 Agent 日历 | 本应用 | **tenant_access_token** | 用户 OAuth 多为 reader，直接删会 403 `191002` |
| 历史混用（DB 指 Agent 但个人已有同 id） | — | 先 tenant 删 Agent；个人侧 PATCH，无则 POST | `sync_todo_calendar` / migrate 脚本 |

**运维脚本：**

| 脚本 | 用途 |
|------|------|
| `scripts/feishu_purge_orphan_events.py` | 清理 Agent 日历上**无看板对应**的孤儿日程 |
| `scripts/feishu_migrate_agent_events_to_personal.py` | 看板仍有的待办：从 Agent 日历迁到个人主日历 |

**任务与日历 id 不可混用：** `feishu_task_guid` ≠ `feishu_event_id`

---

## 四点五、Memory Gateway 行为轨迹（v1.7.138+）

看板在关键业务动作后 **fire-and-forget** 调用本机 Memory Gateway `POST /capture`，写入 L0 中文叙述（user/assistant 双行），供 L1 episodic 提取。

| 项 | 说明 |
|----|------|
| 模块 | `memory_capture.py` |
| 开关 | 默认 **有** `MEMORY_GATEWAY_API_KEY` / `TDAI_GATEWAY_API_KEY`（或 `/etc/memory-tencentdb.env`）时开启；`MEMORY_CAPTURE_ENABLED=0` 关闭 |
| Gateway URL | `MEMORY_GATEWAY_URL`，默认 `http://127.0.0.1:8420` |
| 内部补录 | `POST /api/internal/memory/capture`，Header `X-Onboarding-Intel-Token`（同资讯 internal API） |
| 失败策略 | 捕获异常仅 `debug` 日志，**不影响** 看板主流程 |

**主要捕获域：** `goal` / `todo` / `comm` / `email` / `intel` / `kb` / `activity`（内部信封）。

**自检脚本：** `python3 scripts/simulate_memory_capture.py`（mock Gateway，扫描叙述体规则）。

**Embedding 供 Gateway：** `POST /v1/embeddings`（Bearer `EMBEDDING_SERVICE_API_KEY` 或 localhost），见 `embedding_openai_api.py`。

---

## 五、前端一致性清单

- [x] 待办/目标/详情：状态、优先级、分类用 **`meta-chip`** / **`ChipPicker`**
- [x] 编辑弹窗：关联目标在底部
- [x] 模块 hash 路由（`#todos` 等）
- [x] 筛选文案：「按**状态**筛选」「按**分类**分组」
- [x] 新建待办入口（待办页 **+** 按钮，v1.5.3）
- [x] 待办分组默认「按目标」（v1.6.0 移除 Action 层）
- [x] 目标/待办/沟通：紧凑弹窗 + 展开更多（v1.7.2）
- [x] 沟通：四 Tab + 四行卡片 + 三档分栏 + 分类分色 + 分栏标题分色 + 审计左右两栏（v1.7.26）

---

## 六、废弃资产

| 文件 / 概念 | 说明 |
|------|------|
| `todos.json` | 旧 Hermes 格式，与当前 schema **不兼容** |
| `sync_todos.py` | **已删除**（旧 Hermes todos.json 导入，勿恢复） |
| `feishu_calendar_fix.py` | **已删除**（一次性调试脚本） |
| `migrate_ddl_normalize.py` | **已删除**（一次性 DDL 迁移，已跑完） |
| **Action 实体** | v1.6.0 起移除；原行动项语义由 **短期目标** 承担 |

---

## 七、变更记录

| 版本 | 变更 |
|------|------|
| 1.7.80 | UI 术语：**AI工作助手**；贴纸图标库与分层 UI 见 FEATURES §UI |
| 1.7.65 | 文档：FEATURES / OUTPUT / AI_ASSISTANT 路线图；kb_items §3.4b |
| 1.7.63–64 | 知识库飞书同步 + webhook；`feishu_modified_at` / `feishu_export_token` |
| 1.7.58–62 | `kb_items` RAG；混合检索；双击编辑；客观/主观字段 |
| 1.7.54 | Agent 日历删日程用 tenant token；看板日程迁个人日历（migrate + purge）；sync 不再 skip Agent 挂接 |
| 1.7.50 | 群可见性（免打扰/强关联）；飞书免打扰同步；日历删除按关联 id（含历史 Agent）；新建日程仅个人日历；部署/seed 数据隔离 |
| 1.7.26 | 分栏标题分色加粗；审计区左右两栏 |
| 1.7.25 | 分类 purpose 分色加大；审计区纵向全宽对齐 |
| 1.7.24 | 四行卡片（正文/回复分行） |
| 1.7.23 | 三档分栏；手动回复 ⇒ 已读 |
| 1.7.22 | 卡片标题行修复 |
| 1.7.21 | 沟通 demo 矩阵 22 条；purge/reseed；`ONBOARDING_DEMO_DATA` |
| 1.7.20 | 群聊 Tab 分栏；`sender_type`；沟通数据 repair；移除卡片高优标签 |
| 1.7.19 | 沟通卡片三行布局、标签固定顺序、邮件/通知号展示规范（见 COMMUNICATION.md） |
| 1.7.3 | 对话轮次分组 + 待办/目标自动关联（skill v1.1） |
| 1.7.2 | 目标新建修复；待办/目标紧凑弹窗与动态表单 |
| 1.7.1 | 自动回复/审计预留：字段、待审计队列 UI、config API、skill 占位 |
| 1.7.0 | 沟通模块：飞书 IM 同步、三 Tab、目的分类、已读/已回复、Hermes skill |
| 1.6.1 | 目标 description / 待办 note 详情字段（500 字、悬浮展示、飞书日程同步） |
| 1.6.0 | **移除 Action 层**：`goals → todos` 两层；删除 `/api/actions`；待办分组「按目标」 |
| 1.5.0 | 对齐审计：DELETE todo、domain/link 校验、飞书日历删除/重开、UI 统一、personal 迁移 |
| 1.4.0 | 初版领域模型；日历 PATCH 回写 |
| 1.3.x | 待办 abandoned、Chip 分色 |
| 1.1.x | 飞书 task/calendar source |
