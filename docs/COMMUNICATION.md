# 沟通模块 — 概念、功能与验收

> **维护要求：** 修改沟通卡片 UI、Tab 语义、标签顺序或字段展示时，**先更新本文**与 [`DOMAIN_MODEL.md`](./DOMAIN_MODEL.md)，再改代码。  
> **当前版本：** `1.7.50`（见 [`VERSION`](../VERSION)）

---

## 一、核心概念

### 1.1 模块定位

**沟通（Communication）** 是把飞书 IM、邮件等外部消息聚合到看板上的只读收件箱 + 轻量标注层：

- **已读 / 未读**：邮件可改且 **同步至 IMAP 邮箱**（v1.7.33）；飞书消息 **不可在看板改**（无同步 API）
- **已回复 / 未回复**：客观状态（同步检测 / 审计通过后自动回复），**看板不可手动改**
- **沟通目的（purpose）**：Hermes skill 或规则分类；飞书为 **通知 / 任务 / 咨询 / 未分类**；邮件另增 **营销**（见 §1.7）
- **关联**：可挂 `todo_id`（优先）或 `goal_id`；由对话轮次闭合后自动推断，也可双击卡片手动改

### 1.2 四个 Tab

| Tab | `conv_type` / 过滤 | 包含内容 |
|-----|-------------------|----------|
| **重点对话** | `high_priority_p2p` | 高优先级点对点人聊 |
| **点对点沟通** | `p2p` | 普通人聊；含「未自动回复」+「已自动回复（待审计/已审计）」两栏 |
| **群聊通知** | `group` | 群聊、话题群、机器人、公众号、通知助手等 |
| **邮件** | `channel=email` | IMAP 收件箱；正文为 **【主题】摘要** |

**默认列表过滤（飞书三 Tab）：** 近 2 天 **或** 未读 **或** 未回复 **或** 待审计（`audit_status=pending`）。  
**邮件 Tab：** 近 2 天 + 收件人含我 + 未读 + 未回复 + 非垃圾箱（`GET ?email_inbox=true`）。

### 1.3 分栏（已读 × 已回复）

列表按 **三档** 分栏（v1.7.23+）：

| 分栏 | 条件 |
|------|------|
| 未读 · 未回复 | `read_status=unread` 且 `reply_status=unreplied` |
| 已读 · 未回复 | `read_status=read` 且 `reply_status=unreplied` |
| 已回复 | `reply_status=replied`（含手动与自动回复） |

**业务规则：** 手动回复 ⇒ 必已读。仅 **自动回复**（`reply_is_auto=1`）可出现「未读 + 已回复」；PATCH 与启动 repair 会校正历史脏数据。

### 1.4 通知号 / 公众号

群聊 Tab 内，若会话名或发送者匹配 **机器人 / 助手 / bot / 公众号 / 通知助手 / 系统消息**，或 `sender_type=app`，则视为 **通知号消息**：

- **标题行**：号名 · 时间（不用「发送者：」前缀）
- **正文行**：通知正文（单行省略，悬浮看全文）

### 1.5 群聊 Tab 分栏（v1.7.20）

| 区块 | 条件 |
|------|------|
| **群聊** | `conv_type=group` 且非通知号 |
| **通知号 · 公众号** | `sender_type=app` 或名称匹配机器人/助手/公众号等 |

通知号卡片标题用 **号名 · 时间**（群内的 bot 消息取 `sender_name`，不用群名）。

### 1.6 一轮对话（分类上下文）

**一轮对话** = 发起者首条 → 他人回复 → 至发起者再次发消息前。  
闭合后轮次写入 `purpose`、高优标记、待办/目标关联；详见 [`DOMAIN_MODEL.md` §2.3–2.4](./DOMAIN_MODEL.md)。

### 1.7 邮件 Tab（v1.7.31）

| 能力 | 说明 |
|------|------|
| **正文展示** | `【主题】AI 摘要`（`ai_summary`；Hermes `onboarding-email-enrich` skill，失败时规则兜底） |
| **目的分类** | 通知 / 询问 / 营销 / 任务 / 其他（DB 值 `notify` / `consult` / `marketing` / `task` / `unclassified`） |
| **来源标识** | 标签行显示 `QQ邮箱 · your-qq@example.com` 等（`mailbox_provider` + `mailbox_address`） |
| **双击打开** | 邮件卡片双击 → 跳转邮箱（QQ：`wx.mail.qq.com`；Gmail：Message-ID 搜索；否则 `mailto:`） |
| **标签简略** | 过长标签 ellipsis + 悬停全文；超出 4 个显示 `+N` |
| **自动同步** | **IMAP IDLE** 常驻感知 + cron **每 2 小时**补漏（`email_idle_worker` + `email_sync.py`） |

同步时模块：`email_client.py` + `email_classifier.py` + Hermes skill `onboarding-email-enrich`（`hermes_client.run_headless_skill`，失败时规则兜底）。

### 1.8 群消息进看板规则（v1.7.50）

实现：`communication_visibility.py`；飞书免打扰同步：`feishu_im_client.sync_feishu_mute_settings`。

| 会话类型 | 进看板条件 |
|----------|------------|
| **点对点** | 全部 |
| **免打扰群** | 仅 @我、@全体成员/@所有人/@all、引用/回复我的消息 |
| **普通群** | 上述三者 **或** 大模型判定与活跃目标/待办 **强相关**（`link_confidence=high` 且 `todo_id` / `goal_id` 非空） |

**免打扰来源（二选一即生效）：**

1. 飞书 App 群消息免打扰 → DB `communication_chat_settings.feishu_muted`
2. 看板手动「屏蔽群」→ DB `communication_chat_settings.muted`

免打扰群内、无 @/引用 触发的消息：`board_visible=0`，`hidden_reason=group_muted`，且 **跳过 Hermes 分类**。

规则变更后重算：`POST /api/communications/recompute-visibility`。

### 1.9 主动感知 + 定时补漏（v1.7.57）

**原则：** 平时靠推送/IDLE **只拉增量**；cron **每 2 小时**跑一遍 reconcile，防止遗漏。

#### 飞书 IM

| 方式 | 作用 | 配置 |
|------|------|------|
| **事件订阅 Webhook** | 飞书有新消息 → `POST /api/webhooks/feishu/events` → 入库 + 单会话补拉 | 见下表 |
| **cron 补漏** | `feishu_im_sync.py --reconcile`，每 **2 小时** | `deploy/onboarding-feishu-sync.cron` |

#### 飞书日历

| 方式 | 作用 | 配置 |
|------|------|------|
| **平台事件 + API 订阅** | `calendar.calendar.event.changed_v4` → Webhook → 拉取/推送个人主日历 | 见下表 |
| **cron 补漏** | `feishu_calendar_sync.py --reconcile`，每 **2 小时** | 同上 |
| **任务同步** | 仍 **每 5 分钟** `feishu_task_sync.py` | 同上 |

**Webhook 配置（飞书开放平台 → 事件与回调 → 事件配置）：**

1. 订阅方式：**将事件发送至开发者服务器**
2. 请求地址：`https://your-domain.example.com/api/webhooks/feishu/events`
3. **加密（可选）**：平台未开启加密策略则无需配置；若日后开启，再写入 `.env`：
   ```bash
   FEISHU_VERIFICATION_TOKEN=...
   FEISHU_ENCRYPT_KEY=...
   ```
   并 `systemctl restart onboarding-api`。未配置时 Webhook **默认明文**，当前生产即此模式。
4. 订阅事件（至少）：
   - `im.message.receive_v1` — IM 消息
   - `calendar.calendar.event.changed_v4` — 日程变更
   - （可选）`calendar.calendar.changed_v4` — 日历列表变更时自动重订阅
5. **日历 API 订阅（必做一步）**：平台勾选事件后，还需以用户身份订阅个人日历：
   ```bash
   python3 scripts/feishu_calendar_subscribe.py
   ```
   OAuth 刷新后或换日历时再跑一次。
6. 权限：IM 群全量需 `im:message.group_msg:readonly`；日历需 `calendar:calendar`（或 readonly）

#### 邮件

| 方式 | 作用 | 配置 |
|------|------|------|
| **IMAP IDLE** | QQ/Gmail INBOX 有新信 → 触发增量 sync | `systemctl enable onboarding-email-idle` |
| **cron 补漏** | 每 **2 小时** 09:00–21:00 全量扫一遍 | `deploy/onboarding-email-sync.cron` |

模板：`deploy/onboarding-email-idle.service`

---

## 二、卡片 UI 规范（v1.7.24+）

所有 Tab 使用 **统一四行布局**：

| 行 | CSS | 内容 |
|----|-----|------|
| **① 标题** | `.comm-card-head` | **人/群/邮箱 · 时间**（大字）；**底部分隔线** |
| **② 正文** | `.comm-card-body` | 对方消息（群聊含 `发送者：`） |
| **③ 回复** | `.comm-card-reply-row` | **我的回复：** … / **【自动回复】** … / **未回复** chip |
| **④ 标签** | `.comm-card-meta-row` | 分类 → 已读 → 其余 |

各行单行 ellipsis，悬浮 Tooltip 看全文。不使用 Ant Design `Card` 的 `title` 属性。

### 2.1 第一行 — 标题（headline，卡片最上方大字）

**注意：** 不使用 Ant Design `Card` 的 `title` 属性（会误渲染成顶部大标题）。标题由 `.comm-card-head` 渲染。

单行，不换行；未读加粗；**标题行下方 1px 分隔线**（`.comm-card-head` `border-bottom`），邮件等场景便于区分标题与正文。格式 **`主体 · 时间`**：

| 场景 | 主体来源 | 示例 |
|------|----------|------|
| 重点 / 点对点 | `sender_name`（fallback `chat_name`） | `张三 · 今天 14:30` |
| 群聊（人发） | `chat_name` | `产品讨论群 · 昨天 09:15` |
| 群聊（通知号） | `chat_name` 或 `sender_name` | `飞书助手 · 今天 08:00` |
| 邮件 | `sender_email`（fallback `sender_name`） | `alice@corp.com · 06-13 16:20` |

**邮件正文（v1.7.31）：** `【title】ai_summary`；无摘要时 fallback 到 `body` 片段。

时间格式由 `formatCommTime(received_at)` 决定。

### 2.2 第二行 — 正文（对方消息）

仅展示对方发来的内容，不含回复。

### 2.3 第三行 — 我的回复 / 未回复

| 情况 | 展示 |
|------|------|
| 有 `reply_body` | `我的回复：…` 或 `【自动回复】…` |
| 未回复 | **未回复** chip |

### 2.4 第四行 — 标签（固定顺序）

| 顺序 | 标签 | 说明 |
|------|------|------|
| **①** | 沟通目的 | **分色 + 略大**（`.comm-purpose-chip`）：通知=蓝 / 发布任务=金 / 咨询=紫 / **营销=粉** / 未分类=灰；邮件 Tab 文案为 通知/询问/营销/任务/其他 |
| **②** | 已读 / 未读 | `read_status` |
| **③+** | 其余 | 审计、@我、**邮箱来源**、待办· 等；过长省略，悬停看全文；超过 4 个显示 `+N` |

### 2.5 分栏标题样式（v1.7.26）

各分栏 **标题行**（非卡片内标签）使用 `.comm-section-title`，**加粗 + 左侧色条 + 分色文字**，与卡片金色内容区分：

| 分栏 | CSS 修饰 | 色 |
|------|----------|-----|
| 未读 · 未回复 | `--unread_unreplied` | 红 |
| 已读 · 未回复 | `--read_unreplied` | 黄 |
| 已回复 | `--replied` | 绿 |
| 未自动回复 | `--manual` | 蓝 |
| 已自动回复 | `--auto` | 紫 |
| 群聊 / 通知号 | `--group` / `--notify` | 灰 / 天蓝 |

### 2.6 点对点 · 审计区（v1.7.26）

「已自动回复」下 **待审计 | 已审计** 为 **左右两栏**（`.comm-audit-columns` 双列网格）；待审计卡片可 **拖至右侧「已审计」** 或点通过/驳回。栏标题同样分色（待审计=黄 / 已审计=绿）。

### 2.7 交互

| 操作 | 行为 |
|------|------|
| 悬浮卡片 | Tooltip 全文（标题 + 正文 + 回复/草稿） |
| 双击卡片 | **邮件**：跳转邮箱（`open_url`）；**其它**：打开编辑弹窗 |
| 已读切换 | **邮件**：可改，同步 IMAP（标签 ✓/⚠）；**飞书**：不可改 |
| 回复状态 | **只读**；由同步 / 实际回复 / 审计通过自动更新 |
| 点击「发布任务」/「任务」 | 直接打开待办新建/编辑弹窗（v1.7.18+） |
| 点对点 · 待审计 | 可拖动至「已审计」；或通过 / 驳回按钮 |

---

## 三、功能清单

| # | 功能 | 版本 | 状态 |
|---|------|------|------|
| F1 | 飞书 IM 同步入库 | 1.7.0 | ✅ |
| F2 | 四 Tab + Tab 红点 / 已读确认 | 1.7.x | ✅ |
| F3 | 已读/未读 × 已回复/未回复 四栏分栏 | 1.7.x | ✅ |
| F4 | Hermes 目的分类 + 规则兜底 | 1.7.0+ | ✅ |
| F5 | 对话轮次 + 待办/目标自动关联 | 1.7.3 | ✅ |
| F6 | 群聊可见性规则 + 屏蔽群 + 移出看板 | 1.7.5 | ✅ |
| F7 | 邮件 Tab + IMAP 同步 | 1.7.6 | ✅ |
| F8 | 咨询自动回复（先发出 + 待审计） | 1.7.118 | ✅（`COMM_AUTO_REPLY_ENABLED`；dry-run 联调 `scripts/test_auto_reply.py`） |
| F9 | 卡片展示 `reply_body` + 【自动回复】前缀 | 1.7.17 | ✅ |
| F10 | 发布任务标签 → 待办弹窗 | 1.7.18 | ✅ |
| F11 | **统一三行卡片布局 + 标签顺序 + 单行 Tooltip** | **1.7.19** | ✅ |
| F12 | 话题群归入群聊 Tab（非点对点） | 1.7.16 | ✅ |
| F13 | 结构化测试数据（22 条）+ 正式启用清理脚本 | 1.7.21 | ✅ |
| F14 | 卡片标题行：第一行大字 = 人/群/邮箱 · 时间 | 1.7.22 | ✅ |
| F15 | 四行卡片：标题 / 正文 / 回复行 / 标签 | 1.7.24 | ✅ |
| F16 | 三档分栏 + 手动回复必已读 | 1.7.23 | ✅ |
| F17 | 分类标签分色加大 | 1.7.25 | ✅ |
| F18 | 分栏标题分色加粗；审计区左右两栏 | 1.7.26 | ✅ |
| F19 | 飞书 App 免打扰同步 + 群可见性 v2（high 强关联） | 1.7.50 | ✅ |
| F20 | 飞书 IM **Webhook 事件订阅** + 单会话增量补拉 | 1.7.56 | ✅ 需开放平台配置 |
| F21 | 邮件 **IMAP IDLE** 推送 + 2h cron 补漏 | 1.7.56 | ✅ 需 systemd |
| F22 | **知识库** RAG 检索 + 资讯沉淀 + 卡片 UI | 1.7.58 | ✅ Agent 待下一阶段 |

---

## 四、测试数据与正式启用

### 4.1 测试数据矩阵

API 启动时默认 upsert **22 条** demo 行（`ONBOARDING_DEMO_DATA=1`，默认开启）。  
所有 demo 的 `id` 以 `demo` 开头，`external_message_id` 以 `demo-msg-` 开头。

| Tab / 区块 | 已读×回复覆盖 | 示例 id |
|------------|---------------|---------|
| **重点对话** | 未读未回复 / 已读未回复 / 未读已回复 / 已读已回复 | `demo_hp_*` |
| **点对点** | 同上四象限 | `demo_p2p_*` |
| **群聊 · 群聊** | 同上四象限 | `demo_group_*` |
| **群聊 · 通知号** | 同上四象限 | `demo_notify_*` |
| **邮件** | 同上四象限 | `demo_email_*` |
| **点对点 · 待审计** | 自动回复草稿 | `demo_audit` |
| **点对点 · 已审计** | 已回复 + 【自动回复】 | `demo_audit_done` |

开发环境刷新 demo：

```bash
DB_PATH=./data.db python3 scripts/reseed_demo_communications.py
```

### 4.2 正式启用：一键清理 + 重新同步

**目标：** 去掉全部测试数据，只保留飞书 / 邮件真实同步结果。

```bash
# 在服务器上（或本地指定 DB_PATH）
cd /opt/onboarding-dashboard

# 1. 清理 demo（可加 --sync-feishu --sync-email 清理后立即拉真实数据）
DB_PATH=/opt/onboarding-dashboard/data.db \
  python3 scripts/purge_demo_communications.py --yes --sync-feishu --sync-email

# 2. 关闭后续自动灌 demo（写入 .env）
echo 'ONBOARDING_DEMO_DATA=0' >> .env   # 若已有则改为 0

# 3. 重启 API
systemctl restart onboarding-api
```

**说明：**

| 步骤 | 作用 |
|------|------|
| `purge_demo_communications.py` | 删除所有 `demo*` 行；不删真实 `external_message_id` |
| `ONBOARDING_DEMO_DATA=0` | 重启后 **不再** 自动插入 demo |
| `--sync-feishu` | 调 `feishu_im_sync` 拉 IM |
| `--sync-email` | 调 IMAP（未配置时不会灌 demo） |

仅清理、手动同步：

```bash
python3 scripts/purge_demo_communications.py --yes
python3 scripts/feishu_im_sync.py
python3 scripts/email_sync.py   # 或 cron：09:00–21:00 每 30 分钟
curl -X POST -H "Cookie: …" https://your-domain.example.com/api/sync/email
```

---

## 五、数据字段（展示相关）

| 字段 | 用途 |
|------|------|
| `sender_name` / `chat_name` | 标题主体 |
| `sender_email` | 邮件标题主体 |
| `title` / `body` | 正文；邮件 `title` 进 `【】`，展示优先 `ai_summary` |
| `ai_summary` | 邮件 Agent/规则摘要（v1.7.31） |
| `mailbox_provider` / `mailbox_address` | 邮件来源（qq / gmail / feishu + 地址） |
| `open_url` | 邮件双击跳转 URL |
| `reply_body` / `reply_is_auto` | 第二行回复展示 |
| `reply_status` | 未回复 chip / 已回复标签 |
| `read_status` | 标题加粗 + 第二标签；邮件改后 IMAP 同步 |
| `read_sync_status` | 邮件已读同步：`synced` / `failed` |
| `read_sync_error` | 同步失败原因 |
| `purpose` | 第一标签 |
| `received_at` | 标题时间 |
| `channel` | `feishu` / `email` |
| `conv_type` | Tab 归属 |
| `chat_mode` | 群 vs 话题群 |
| `sender_type` | `app` → 通知号 |

完整 ER 与 API 见 [`DOMAIN_MODEL.md` §2.3](./DOMAIN_MODEL.md)。

---

## 六、测试要求

### 6.1 自动化（发布前必跑）

```bash
./scripts/verify_release.sh    # API 冒烟（需 ONBOARDING_AUTH_PASSWORD 或免鉴权环境）
./scripts/browser_smoke.sh      # 页面不黑屏、#communication 可打开
```

### 6.2 浏览器 UI — 卡片布局（v1.7.19 阻断项）

在 `#communication` 各 Tab 逐条核对：

| # | 场景 | 操作 | 预期 |
|---|------|------|------|
| C1 | 重点对话 | 看 `demo_hp_*` | **① 人·时间 ② 正文 ③ 回复/未回复 ④ 标签** |
| C1b | 无 Card 头 | 任意卡片 | 顶部无「双击编辑…」大字 |
| C1c | 分类颜色 | 不同 purpose | 蓝/金/紫/灰，`.comm-purpose-chip` 略大 |
| C1d | 审计对齐 | 点对点 Tab | 待审计/已审计 **纵向** 全宽，与上方卡片对齐 |
| C2 | 点对点 | 同上 | 标题 = **人 · 时间**；未回复卡片右侧有 **未回复** chip |
| C3 | 群聊 · 人消息 | 找群聊卡片 | 标题 = **群名 · 时间**；正文含 **发送者：** |
| C4 | 群聊 · 通知号 | 找助手/公众号类 | 在「通知号 · 公众号」区块；标题 = **号名 · 时间** |
| C4b | 群聊分栏 | 群聊 Tab | 上方「群聊」、下方「通知号 · 公众号」两块 |
| C5 | 邮件 | 打开邮件 Tab | 标题 = **邮箱 · 时间**；正文 = **【主题】摘要**；标签含 **QQ邮箱 · 地址** |
| C5b | 邮件双击 | 双击真实邮件卡片 | 新标签页打开 QQ/Gmail（或 mailto） |
| C5c | 邮件分类 | 不同 purpose | 通知/询问/营销/任务/其他；营销=粉色 chip |
| C6 | 已回复 | 找有回复的消息 | 正文行 ` · 回复内容`；第三行有 **已回复** 标签 |
| C7 | 自动回复 | 找 `reply_is_auto` 数据 | 回复前带 **【自动回复】** |
| C8 | 标签顺序 | 任意卡片 | **目的 → 已读 → 其他**；四 Tab 顺序一致；**无「高优」标签** |
| C9 | 单行省略 | 长正文卡片 | 不换行；悬浮 Tooltip 见全文 |
| C10 | 未读样式 | 未读卡片 | 标题加粗 |
| C11 | 双击编辑 | 双击飞书卡片 | 编辑弹窗；可改目的/已读/回复 |
| C12 | 发布任务 | 点击「发布任务」标签 | 打开待办弹窗（无单独 ＋待办 按钮） |

### 6.3 点对点 · 自动回复分栏

| # | 场景 | 预期 |
|---|------|------|
| C13 | 未自动回复区 | 四象限分栏 + 统一卡片 |
| C14 | 待审计 | 可拖入「已审计」；卡片含通过/驳回 |
| C15 | 审计通过 | 草稿写入 `reply_body`，卡片第二行显示回复 |

### 6.4 API / 同步（回归）

| # | 检查 | 预期 |
|---|------|------|
| C16 | `GET /api/communications?conv_type=p2p` | 200；字段含 `reply_body` |
| C17 | `PATCH /api/communications/{id}` | 可更新 `read_status` / `purpose` / `reply_body` |
| C18 | `POST /api/sync/feishu-im` | 200（需 IM 权限） |
| C19 | `POST /api/sync/email` | 200 或配置缺失提示（IMAP 可选） |

### 6.5 已知不测项

- 自动回复 **实际发送**（仅占位）
- Hermes 分类准确率（依赖外部服务，失败时规则兜底即可）

---

## 七、相关文档

| 文档 | 内容 |
|------|------|
| [`DOMAIN_MODEL.md`](./DOMAIN_MODEL.md) | 实体字段、Tab 过滤、群可见性、API |
| [`ACCEPTANCE.md`](./ACCEPTANCE.md) | 全站发布验收清单 |
| [`USER_ACTIONS.md`](./USER_ACTIONS.md) | OAuth、Hermes、IMAP 等需人工配置项 |
| [`CHANGELOG.md`](../CHANGELOG.md) | 版本变更 |

---

## 八、变更记录

| 版本 | 变更 |
|------|------|
| 1.7.26 | 分栏标题分色加粗；审计区左右两栏 |
| 1.7.25 | 分类标签分色加大；审计区纵向全宽对齐 |
| 1.7.24 | 四行卡片：正文与回复分行 |
| 1.7.23 | 三档分栏；手动回复必已读 |
| 1.7.22 | 卡片标题行；移除 Ant Card title |
| 1.7.21 | 22 条结构化 demo 数据；purge/reseed 脚本；`ONBOARDING_DEMO_DATA` |
| 1.7.20 | 群聊/通知分栏；`sender_type` + 数据 repair；移除高优标签 |
| 1.7.19 | 统一三行卡片；标签顺序；邮件 `【标题】正文`；通知号标题 |
| 1.7.18 | 发布任务 → 待办弹窗 |
| 1.7.17 | 展示 reply_body / 自动回复前缀 |
| 1.7.16 | 话题群修复 conv_type |
| 1.7.0 | 沟通模块初版 |
