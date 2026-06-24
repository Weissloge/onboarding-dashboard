# 需你手动完成的事项

> 下列步骤 **Agent 无法代劳** 或依赖你的飞书/Hermes/邮箱账号与权限。  
> **当前状态（2026-06-17 · v1.7.97）：** AI工作助手为 **Hermes WebUI iframe**；Hermes **≥ 0.3.62.23**；全站 skill 名带 `onboarding-` 前缀。  
> **功能总览：** [`FEATURES.md`](./FEATURES.md) · **助手：** [`AI_ASSISTANT.md`](./AI_ASSISTANT.md)

---

## 零、处理清单（2026-06-14 · v1.7.54）

按优先级排序。✅ = 已验证或代码已就绪；⏳ = 待你操作。

| 优先级 | # | 状态 | 你要做什么 | 模块 | 预计耗时 |
|--------|---|------|-----------|------|----------|
| **P0** | **U1** | ⏳ | **部署 v1.7.65**（见下方 §部署） | 全量 | 10 min |
| P0 | U22 | ✅ | 飞书 OAuth 含 drive/docx/wiki（重新授权） | 知识库 | — |
| P0 | U23 | ⏳ | 飞书后台订阅 `drive.file.edit_v1` 等 → webhook URL | 知识库实时 | 5 min |
| P0 | U5 | ✅ | Hermes + 看板密码已写入服务器 `.env` | Hermes | — |
| P0 | U17 | ✅ | 生产 `ONBOARDING_SEED_DATA` 未设 / `ONBOARDING_DEMO_DATA=0` | 数据隔离 | — |
| P0 | U18 | ⏳ | 部署后 `POST /api/communications/recompute-visibility`（若刚升级群规则） | 群可见性 | 1 min |
| P0 | U14 | ✅ | 飞书日历 sync UNIQUE（v1.7.37） | 日历↔待办 | — |
| P0 | U19 | ✅ | 删看板待办 → 飞书日程消失（个人或历史冬马；Agent 用 tenant token） | 日历删除 | — |
| P0 | U20 | ✅ | 新建有 ddl 待办 → 仅进 **个人主日历** | 日历写入 | — |
| P0 | U21 | ✅ | 冬马遗留：已跑 purge + migrate（看板日程仅在个人日历） | 日历迁移 | — |
| P0 | U15 | ✅ | QQ + Gmail 双邮箱 IMAP | 邮件 Tab | — |
| P1 | U16 | ✅ | demo 已清 + `ONBOARDING_DEMO_DATA=0` | 沟通 go-live | — |
| P2 | U7 | ⏳ 可选 | 待办/目标标题与聊天用语对齐 | 沟通关联 | 持续 |
| P3 | U8–U10 | ⏳ 可选 | 自动回复管线（仅占位） | 自动回复 | 按需 |

**建议下一步：** 完成 U1 部署；日常用即可。若冬马又出现孤儿日程：`feishu_purge_orphan_events.py --apply`。

### 部署（U1）

```bash
# 本地（推荐，不覆盖生产 data.db）
./scripts/deploy_prod.sh

# 或服务器 git pull（若生产目录是 git clone）
ssh root@YOUR_SERVER_IP
cd /opt/onboarding-dashboard && git pull && systemctl restart onboarding-api
```

验收：侧边栏 **v1.7.97**；`./scripts/verify_release.sh` 全绿；侧栏 AI 展开为 Hermes iframe；Hermes skill 列表可见 `onboarding-*`。

---

## 一、必做（沟通 + 飞书 IM）

| # | 你要做什么 | 服务于 | 怎么做 | 验收 |
|---|-----------|--------|--------|------|
| U1 | **服务器部署最新版** | 全部新功能 | `./scripts/deploy_prod.sh` 或 `git pull` + restart | 侧边栏 `v1.7.65` |
| U2 | **确认飞书 OAuth 有效** | 日历/任务/IM 同步 | 服务器 `.env` 有 `FEISHU_USER_REFRESH_TOKEN`；`.feishu_token.json` 存在 | `POST /api/sync/feishu-tasks` 返回 200 |
| U3 | **开通飞书 IM 读权限** | ◎ 沟通 · IM 同步 | 飞书开放平台 → 应用 → 权限：`im:message` 相关 | `POST /api/sync/feishu-im` 200；`created` ≥ 0 |
| U4 | **IM 同步 cron（每 5 分钟）** | 沟通自动入库 | `/etc/cron.d/onboarding-feishu-sync` 含 `feishu_im_sync.py` | 日志 `/var/log/onboarding-feishu-sync.log` 有 IM stats |
| U15 | **配置邮箱 IMAP** | ◎ 沟通 · 邮件 Tab | 见下方 [§九、邮箱 IMAP（Gmail / QQ）](#九邮箱-imapgmail--qq) | 邮件 Tab 有真实未读邮件 |

---

## 二、推荐（分类质量 · Hermes）

> **Hermes 跑在哪（`hermes-native` 项目）**
>
> | 项 | 值 |
> |----|-----|
> | 生产机 | **bandwagon** VPS（`ssh bandwagon`） |
> | 公网入口 | **https://hermes.your-domain.example.com** |
> | 代码目录 | `/srv/hermes-native` |
> | 数据目录 | `HERMES_HOME=/srv/hermes-native/data` |
> | **hermes-webui** | `127.0.0.1:8787` — 看板调这一层 |
> | hermes-agentd | `127.0.0.1:8799` — WebUI 内部桥接，看板**不必**另起 |
>
> 看板在 **YOUR_SERVER_IP**，与 Hermes **不同机**。

| # | 你要做什么 | 服务于 | 怎么做 | 验收 |
|---|-----------|--------|--------|------|
| U5 | **配置 Hermes 地址 + 密码** | 沟通分类 + **AI助手 iframe** + 摘要 | 看板 `.env`：`HERMES_BASE_URL`、`HERMES_PASSWORD`（embed 签名默认同密码） | 侧栏 AI 展开为 WebUI；`curl …/api/assistant/embed` 返回 `url` |
| U6 | **Hermes 部署 ≥ 0.3.62.23** | embed + 会话列表 | bandwagon：`bash /srv/hermes-native/scripts/prod-update.sh` | `cat /srv/hermes-native/VERSION` ≥ 0.3.62.23；`/api/sessions` 非 500 |
| U7 | **准备候选待办/目标** | 轮次关联 | 标题与聊天用语一致 | 卡片出现「待办·」「目标·」 |
| U8 | **同步 onboarding skills 到 Hermes** | 全部 skill 任务 | `bash /srv/hermes-native/scripts/seed-runtime-overlay.sh` | `grep '^name:' …/board-assistant/SKILL.md` 含 `onboarding-board-assistant` |

---

## 三、可选（自动回复 · 尚未实现发送）

| # | 你要做什么 | 服务于 | 说明 |
|---|-----------|--------|------|
| U9 | `COMM_AUTO_REPLY_ENABLED=1` | 咨询自动回复 | 先飞书发出，再 `audit_status=pending`；联调加 `COMM_AUTO_REPLY_DRY_RUN=1` |
| U10 | `scripts/test_auto_reply.py --live --dry-run` | skill 联调 | 验证 Hermes + headless guard + agent API |
| U11 | 「待审计」队列 | 人工审计 UI | 批准/编辑/驳回（已有列表过滤 `audit_queue`） |

---

## 四、运维与验收

| # | 你要做什么 | 服务于 | 怎么做 |
|---|-----------|--------|--------|
| U12 | API 冒烟 | 发布质量 | `./scripts/verify_release.sh` |
| U13 | 浏览器冒烟 | UI 不黑屏 | `./scripts/browser_smoke.sh` |
| U14 | 手工验收 | 目标/待办/沟通 | [`ACCEPTANCE.md`](ACCEPTANCE.md) §二 |
| U15 | 日历 sync 验收 | 日历↔待办 | `POST /api/sync/feishu-calendar` 返回 200（v1.7.37 已修 UNIQUE） |

---

## 七、正式启用：清理测试数据

| # | 你要做什么 | 怎么做 | 验收 |
|---|-----------|--------|------|
| U16 | **清理沟通 demo + 拉真实数据** | 见 [`COMMUNICATION.md`](COMMUNICATION.md) §4.2 | 沟通 Tab 无 `demo_*` 卡片 |
| U16a | 关闭自动灌 demo | `.env` 设 `ONBOARDING_DEMO_DATA=0` 并重启 API | 重启后 demo 不再出现 |
| U16b | 仅开发刷新 demo | `python3 scripts/reseed_demo_communications.py` | 22 条 demo 可见 |

---

## 八、已实现功能 ↔ 你的动作（总览）

| 功能模块 | 已实现 | 还需你做的 |
|----------|--------|-----------|
| 目标 / 待办 CRUD | ✅ | 无（日常用即可） |
| 飞书任务同步 | ✅ | 保持 OAuth 有效（U2） |
| 飞书 IM → 沟通看板 | ✅ | 保持 IM 权限 + cron（U3/U4） |
| 飞书日历 ↔ 待办 DDL | ✅ v1.7.54 | 新建→个人日历；删 Agent→tenant token；遗留 purge/migrate |
| 群消息可见性 / 免打扰 | ✅ v1.7.50 | 部署后 U18 recompute（可选） |
| 部署数据隔离 | ✅ v1.7.50 | 用 `deploy_prod.sh` |
| 沟通 demo 测试矩阵 | ✅ 已清 | U13 验收即可 |
| 邮件 Tab + 四栏分栏 | ✅ | QQ + Gmail 双邮箱（U15） |
| 双击编辑沟通标签 | ✅ | 飞书：U13 验收；邮件：双击跳转邮箱 |
| 发布任务 → ＋待办 | ✅ | U13 验收 |
| Hermes AI 分类 | ✅ 已配 env | 新消息 sync 时自动分类；失败仍规则兜底 |
| 规则兜底分类 | ✅ | 无 |
| ⬡ 资讯 | **v1.7.49** RSS + Agent | cron 09:30/15:00/19:00；见 [`INTEL.md`](./INTEL.md) |
| ▣ 知识库 RAG | ✅ v1.7.58+ | 本机向量；混合检索 |
| 飞书云文档 ↔ 知识库 | ✅ v1.7.63+ | U22 授权；U23 webhook 事件 |
| ◉ 产出 | 静态 demo | **今天**接 API → [`OUTPUT.md`](./OUTPUT.md) |
| ◈ AI 助手 | Demo 话术 | **明天** → [`AI_ASSISTANT.md`](./AI_ASSISTANT.md) |
| 自动回复 / 审计发送 | 占位 | U8–U10 可选 |

---

## 九、邮箱 IMAP（Gmail / QQ）

> **现状（v1.7.37）：** 生产 **QQ**（`your-qq@example.com`）+ **Gmail**（`your-gmail@example.com`）双信箱同步。

### Agent 可代劳（你提供授权码之后）

1. 写入服务器 `/opt/onboarding-dashboard/.env` 五项变量  
2. `systemctl restart onboarding-api`  
3. 调 `POST /api/sync/email` 验证能否拉取  
4. 看板 **◎ 沟通 → 邮件** 点「同步邮件」验收  

### 需要你操作（Agent 无法代劳）

| 步骤 | Gmail（谷歌邮箱） | QQ 邮箱 |
|------|------------------|---------|
| 1. 开 IMAP | [Gmail 设置](https://mail.google.com/mail/u/0/#settings/fwdandpop) → 「转发和 POP/IMAP」→ 启用 IMAP | [QQ 邮箱网页版](https://mail.qq.com) → 设置 → 账户 → 开启 **IMAP/SMTP** |
| 2. 拿专用密码 | Google 账号 → 安全 → 两步验证 → **应用专用密码**（16 位，不是登录密码） | 同一页生成 **授权码**（16 位，不是 QQ 登录密码） |
| 3. 把下面信息给我 | 见下方模板 | 见下方模板 |

**Gmail 追加配置（与 QQ 并存）：**

```text
EMAIL_GMAIL_IMAP_HOST=imap.gmail.com
EMAIL_GMAIL_IMAP_PORT=993
EMAIL_GMAIL_IMAP_USER=你的@gmail.com
EMAIL_GMAIL_IMAP_PASSWORD=Google应用专用密码（16位）
EMAIL_GMAIL_ADDRESS=你的@gmail.com
```

**QQ 保持现有 `EMAIL_*` 不变。**

**请发给我（可私信）：** Gmail 地址 + 应用专用密码（或自行写入服务器 `.env` 上述五项后告诉我，我来重启并测同步）。

配置完成后，看板会拉 **近 2 天、未读、未回复、发给你的** 邮件进「邮件」Tab；已读或已回复的不会重复入库。卡片展示 **【主题】AI 摘要**，并自动分类（通知/询问/营销/任务/其他）。

**自动同步（v1.7.30）：** cron 每天 **09:00–21:00**（北京时间）**每 30 分钟**；**21:00–次日 09:00** 静默。日志 `/var/log/onboarding-email-sync.log`；手动：`python3 scripts/email_sync.py`。

**邮件增强（v1.7.31）：** 同步时 Hermes `onboarding-email-enrich` skill 生成摘要与分类（失败走规则）；标签显示 `QQ邮箱 · 地址`；双击卡片跳转 QQ/Gmail。

---

## 十一、飞书 OAuth：应用权限 vs 用户授权 scope

| 层级 | 在哪配 | 作用 |
|------|--------|------|
| **应用权限** | 飞书开放平台 → 应用 → 权限管理 | 应用**能申请**哪些能力 |
| **用户授权 scope** | `./scripts/feishu_reauth_im.sh` 打开的授权页 | 用户**实际同意**给 token 的能力 |

二者**不是一回事**。开放平台里加了 `calendar:calendar`，若授权 URL 仍带 `calendar:calendar:readonly`，token 里就只有只读，**删不了日程**。

查当前 token scope（生产）：

```bash
ssh root@YOUR_SERVER_IP 'python3 -c "..."'  # 或看 reauth 后 .feishu_token.json
```

删日程 / 写个人日历需要 token 含 **`calendar:calendar`**（不是 readonly）。改 scope 后须 **重新跑** `./scripts/feishu_reauth_im.sh`。

**部署勿覆盖数据：** 只用 `./scripts/deploy_prod.sh`；已删除 `sync_todos.py`、`feishu_calendar_fix.py`、`migrate_ddl_normalize.py` 等危险脚本。

---

## 十、概念对齐（无需操作）

| 概念 | 定义 |
|------|------|
| **一轮对话** | 发起者首条 → 他人回复 → 发起者再发前 |
| **todo 优先** | 有匹配待办则不挂 goal |
| **默认收件箱** | 近 2 天 + 未读 + 未回复 + 待审计 |
| **卡片三行** | 标题 · 正文+回复 · 标签；详见 [`COMMUNICATION.md`](COMMUNICATION.md) |
| **个人主日历** | OAuth 用户默认日历（用户）；**新建**看板日程只写这里 |
| **Agent 日历** | 东马/冬马-hermas 等应用机器人日历；历史日程可 purge/migrate，不再新建 |
| **user token vs tenant token** | 删个人日历日程用用户 OAuth；删 Agent 日历上应用创建的日程用 **tenant_access_token** |
| **孤儿日程** | 飞书有、看板无对应待办 → `feishu_purge_orphan_events.py --apply` |
| **Agent 上的看板日程** | 看板仍有待办但日程还在冬马 → migrate 到个人日历，不从冬马「保留」 |

有阻塞直接在对应 # 反馈。
