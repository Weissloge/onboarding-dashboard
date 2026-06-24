# 发布验收清单

**何时跑：** 每次部署后（`systemctl restart onboarding-api` 若改了后端）。

**通过标准：** 自动化脚本全绿 + 下列手工项按需勾选。

**当前版本：** 见 [`VERSION`](../VERSION)  
**功能清单：** [`FEATURES.md`](./FEATURES.md)  
**沟通专项：** 详见 [`COMMUNICATION.md`](./COMMUNICATION.md) §六

---

## 零、浏览器 UI 回归（阻断）

```bash
./scripts/browser_smoke.sh
# 或：BASE_URL=https://your-domain.example.com ONBOARDING_AUTH_PASSWORD=… ./scripts/browser_smoke.sh
```

脚本从 [`VERSION`](../VERSION) 读取期望版本号；沟通 Tab **无卡片时**仍检查布局空态（点对点/群聊/邮件）。

| # | 场景 | 操作 | 预期 |
|---|------|------|------|
| B1 | 直达待办 | `{BASE_URL}/#todos` | 不黑屏，卡片网格 |
| B2 | 菜单切换 | 目标 → 待办 | 无 `ReferenceError` |
| B3 | 新建待办 | **+** | 弹窗 + ChipPicker |
| B4 | 新建目标 | 目标页 **+** | 弹窗可创建 |
| B5 | 沟通页 | `#communication` | 四 Sub-Tab 可切换 |
| B6 | 点对点布局 | 点对点 Tab | 「未自动回复」「已自动回复」+ 审计两栏（可无卡片） |
| B7 | 群聊/邮件 | 群聊通知 / 邮件 Tab | 分栏或「暂无」；有数据时四行卡片 + purpose chip |
| B8 | 版本号 | 侧边栏 / title | 与 `VERSION` 一致 |
| B9 | 日程「其他」 | 待办页右侧日程侧栏 | 无截止日期的未完成待办出现在 **其他**，标注「无截止日」 |

---

## 一、自动化 API 冒烟

```bash
./scripts/verify_release.sh
# 生产：BASE_URL=https://your-domain.example.com ONBOARDING_AUTH_PASSWORD=…
```

期望：**全部 OK**（含 `POST /api/sync/feishu*`、`/api/sync/email`）。

---

## 二、手工验收（按需）

### 基础设施

| # | 检查项 | 预期 |
|---|--------|------|
| 1 | 页面可访问 | 金红黑 UI |
| 2 | `systemctl is-active onboarding-api` | active |
| 3 | 版本 | 与 `VERSION` 一致 |

### ◎ 沟通（正式数据）

| # | 检查项 | 预期 |
|---|--------|------|
| 18 | 四 Tab | 重点 / 点对点 / 群聊通知 / 邮件 |
| 19 | 四行卡片 | 人·时间 → 正文 → 回复/未回复 → 标签 |
| 20 | 群聊名 / 发送者 | 非 `ou_`/`cli_` id（v1.7.39+） |
| 21 | 邮件 | QQ + Gmail 来源标签；双击跳转 |
| 22 | 已读 | 邮件可 PATCH；飞书只读展示 |
| 23 | 移出看板 | 卡片菜单 → 消失 |
| 24 | 免打扰群 | 飞书 App 免打扰群：普通消息不进看板；@我 仍进 |
| 25 | 普通群强关联 | 非 @ 消息：仅 high 置信关联进看板 |

### ◈ 待办 / 飞书

| # | 检查项 | 预期 |
|---|--------|------|
| 30 | 日历同步 | `POST /api/sync/feishu-calendar` 200 |
| 31 | 删除待办 | 有关联飞书日程时，按 `feishu_calendar_id` 同步删除（个人或历史 Agent 日历） |
| 32 | 新建待办日程 | 有 ddl 的新待办 → 飞书 **个人主日历**（非冬马/Agent 日历） |
| 33 | 删除后不重建 | 看板删除后 cron 拉取不再重建该日程（`feishu_sync_exclusions`） |
| 34 | 已完成不回退 | 看板 done 的飞书任务待办，同步后仍为 done |
| 35 | Agent 日历遗留 | 冬马/东马上无看板对应的日程可被 purge 删除；看板有的仅在个人日历 |
| 36 | 日程无 ddl | 未完成且无截止日的待办 | 出现在日程侧栏 **其他**，显示「无截止日」 |
| 37 | Memory 捕获 | 创建/编辑待办或目标后 | Gateway 可达时 L0 写入不阻塞 API（查 Gateway 日志或跑 `simulate_memory_capture.py`） |

### ▣ 知识库

| # | 检查项 | 预期 |
|---|--------|------|
| 40 | 列表/搜索 | `GET /api/knowledge`；搜关键词有 score |
| 41 | 资讯沉淀 | promote-knowledge → `source_type=intel` |
| 42 | 双击编辑 | 飞书来源标题只读；描述/标签可改 |
| 43 | 同步飞书 | `POST /api/sync/feishu-docs` 200；stats 有 discovered |
| 44 | 反向同步 | 非 feishu 条目 → 选文件夹 → 飞书 docx |

### 正式启用（已完成可跳过）

| # | 操作 | 文档 |
|---|------|------|
| G1 | 清理 demo | [`COMMUNICATION.md`](./COMMUNICATION.md) §4.2 |
| G2 | `ONBOARDING_DEMO_DATA=0` | [`USER_ACTIONS.md`](./USER_ACTIONS.md) U16 |
| G3 | `ONBOARDING_SEED_DATA` 未设或 `0` | 部署后 demo 目标/待办不自动灌入 |
| G4 | 部署用 `scripts/deploy_prod.sh` | 不覆盖生产 `data.db` / `.env` |

---

## 三、改功能时

先读 [`DEVELOPMENT.md`](./DEVELOPMENT.md) 与 [`DOMAIN_MODEL.md`](./DOMAIN_MODEL.md)，改完更新 CHANGELOG + VERSION + 本清单相关行。

---

## 四、已知缺口（下一模块前）

| 项 | 状态 |
|----|------|
| ◉ 产出 | **静态 demo**，待接 API（见 [`OUTPUT.md`](./OUTPUT.md)） |
| ◈ AI 助手 | **Demo 话术**，未接看板 API / RAG（见 [`AI_ASSISTANT.md`](./AI_ASSISTANT.md)） |
| 自动回复发送 | 占位，不真发消息 |
| Hermes 关联命中率 | 持续优化（U7） |
