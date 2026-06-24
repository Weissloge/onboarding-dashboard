# 工作看板 onboarding-dashboard

个人工作看板：**目标 · 待办 · 沟通 · 资讯 · 知识库**，带飞书 / 邮件同步与知识库语义搜索。  
金黑主题 UI；模块导航使用崩铁 Wiki 贴纸图标（见 [`docs/ICON_LIBRARY.md`](docs/ICON_LIBRARY.md)）。

| | |
|---|---|
| **版本** | 见 [`VERSION`](VERSION)（页面角标 `v*` 与之保持一致） |
| **线上** | https://your-domain.example.com |
| **仓库** | `git@github.com:Weissloge/onboarding-dashboard.git` |
| **生产** | `YOUR_SERVER_IP` → `/opt/onboarding-dashboard/` |

---

## 快速开始

```bash
git clone git@github.com:Weissloge/onboarding-dashboard.git
cd onboarding-dashboard
pip install -r requirements.txt
# 知识库向量（可选）：pip install -r requirements-kb.txt

cp .env.example .env   # 若存在；否则见 docs/USER_ACTIONS.md 配置项
DB_PATH=./data.db python3 -m uvicorn server:app --host 0.0.0.0 --port 8000
```

浏览器打开 http://localhost:8000 。首次 OAuth / 密码等见 [`docs/USER_ACTIONS.md`](docs/USER_ACTIONS.md)。

---

## 开发流程

**完整 8 步 SOP：** [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md)

| 步骤 | 做什么 |
|------|--------|
| 1 | 读 [`DEVELOPMENT.md`](docs/DEVELOPMENT.md)（含 **① 开分支 / 多人 Git**）+ [`DOMAIN_MODEL.md`](docs/DOMAIN_MODEL.md) |
| 2 | 在 [`FEATURES.md`](docs/FEATURES.md) / 模块 doc 定功能与概念 |
| 3 | 改代码（`index.html` / `server.py` / `*_client.py`） |
| 4 | 本地 `uvicorn` 验证 |
| 5 | 更新 FEATURES、CHANGELOG、VERSION、相关 `docs/` |
| 6 | `git commit` → `git push`；完结后合并进 `main`，**删除远程功能分支**（见 [DEVELOPMENT §二 ①](docs/DEVELOPMENT.md#多人协作与-git-分支)） |
| 7 | `./scripts/deploy_prod.sh` |
| 8 | `verify_release.sh` + `browser_smoke.sh` + [`ACCEPTANCE.md`](docs/ACCEPTANCE.md) |

---

## 问题排查

**闭环流程：** [`docs/TROUBLESHOOTING.md` §一](docs/TROUBLESHOOTING.md#一排查闭环流程) — ① 读索引/跑脚本 → ② 定模块读代码 → ③ 确认修改预期 → ④ 跳回 [开发流程](docs/DEVELOPMENT.md#二标准工作流8-步) → ⑤ 验证

| 现象 | 先看 |
|------|------|
| 页面 502 / 打不开 | 生产 `systemctl status onboarding-api` → `journalctl -u onboarding-api -n 80` |
| 登录 / API 401 | `.env` 中 `ONBOARDING_AUTH_PASSWORD`；脚本需带密码跑 verify |
| 飞书不同步 / OAuth 报错 | `./scripts/feishu_reauth_im.sh`；日志 `/var/log/onboarding-feishu-sync.log` |
| 邮件 Tab 空 | [`USER_ACTIONS.md`](docs/USER_ACTIONS.md) §九 IMAP 配置 |
| 部署后版本不对 | 是否从集成线 `deploy_prod.sh`；`VERSION` 与 `index.html` 是否一致 |
| UI 黑屏 / 菜单报错 | `./scripts/browser_smoke.sh`；浏览器 Console |

**一键诊断：**

```bash
BASE_URL=https://your-domain.example.com ONBOARDING_AUTH_PASSWORD=… ./scripts/verify_release.sh
BASE_URL=https://your-domain.example.com ONBOARDING_AUTH_PASSWORD=… ./scripts/browser_smoke.sh
```

OAuth、Hermes、cron 等需人工操作的项见 [`docs/USER_ACTIONS.md`](docs/USER_ACTIONS.md)。

---

## 文档索引

| 文档 | 用途 |
|------|------|
| [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) | **开发规范与工作流**（含 [Ant Design / 图标库](docs/DEVELOPMENT.md#前端-ui-与资源)，改代码前必读） |
| [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) | **问题排查**（闭环流程 + 分场景；改代码前确认预期） |
| [`docs/DOMAIN_MODEL.md`](docs/DOMAIN_MODEL.md) | 领域模型、字段字典、概念规范 |
| [`docs/FEATURES.md`](docs/FEATURES.md) | 功能清单 + 路线图 + API 索引 |
| [`CHANGELOG.md`](CHANGELOG.md) | 版本变更记录 |
| [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md) | 发布验收清单 |
| [`docs/USER_ACTIONS.md`](docs/USER_ACTIONS.md) | OAuth、Hermes、需人工完成的运维 |
| [`docs/COMMUNICATION.md`](docs/COMMUNICATION.md) | 沟通模块 |
| [`docs/INTEL.md`](docs/INTEL.md) | 资讯模块 |
| [`docs/KNOWLEDGE.md`](docs/KNOWLEDGE.md) | 知识库（RAG、飞书同步） |
| [`docs/AI_ASSISTANT.md`](docs/AI_ASSISTANT.md) | AI工作助手（Hermes · v1.7.86） |
| [`docs/HERMES_HEADLESS_GUARD.md`](docs/HERMES_HEADLESS_GUARD.md) | 后台 Agent 自动审批/澄清（cron、分类、资讯等） |
| [`docs/ICON_LIBRARY.md`](docs/ICON_LIBRARY.md) | UI 贴纸图标库 |
| [`docs/OUTPUT.md`](docs/OUTPUT.md) | 产出（已合并进知识库，历史说明） |

**改文档时：** 内容写进上表对应文件的已有章节，README 只补链接或一句指向；细则见 [`DEVELOPMENT.md` §一「文档维护」](docs/DEVELOPMENT.md#文档维护写-doc-时) 与 [`.cursor/rules/docs-maintenance.mdc`](.cursor/rules/docs-maintenance.mdc)。

---

## 架构概览

```
 index.html (React SPA)
      │  HTTP /static
      ▼
 server.py · FastAPI
      ├── SQLite (data.db)
      ├── 目标 / 待办 / 沟通 / 资讯 / 知识库 API
      └── 同步：飞书日历·任务·IM·云文档、IMAP 邮件、Hermes Agent（skill 注入）
```

**Hermes 调用：** 后台任务统一经 [`hermes_client.run_headless_skill()`](hermes_client.py)（调一次 skill、拿结果；见 [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) §四 Hermes 调用原则）。侧栏 AI 工作助手例外，走 iframe 持久会话。

**关键入口：** `server.py`（路由）、`index.html`（UI）、`sync_runner.py`（后台同步）、`scripts/deploy_prod.sh`（发布）。

模块与文件对照见 [`DEVELOPMENT.md` §四](docs/DEVELOPMENT.md#四架构速查改代码时)。

---

## 发布与验收

```bash
# 1. 文档与版本（见 DEVELOPMENT.md §⑤）
# 2. git push
./scripts/deploy_prod.sh
./scripts/verify_release.sh
./scripts/browser_smoke.sh
# 生产：BASE_URL=https://your-domain.example.com ONBOARDING_AUTH_PASSWORD=… …
```

`deploy_prod.sh` **不会**覆盖生产 `data.db`、`.env`、飞书 token。  
手工项见 [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md)。

---

## 运维（Cron 摘要）

详情与一次性操作：[`docs/USER_ACTIONS.md`](docs/USER_ACTIONS.md)

| 频率 | 脚本 |
|------|------|
| 每 5 min | `feishu_task_sync.py` |
| 每 2 h | `feishu_calendar_sync.py --reconcile` |
| 每 2 h | `feishu_im_sync.py --reconcile` |
| 每 2 h | `feishu_doc_sync.py`（增量） |
| 每天 04:00 | `feishu_doc_sync.py --reconcile` |

日志：`/var/log/onboarding-feishu-sync.log`

---

## 安全与仓库约定

- **勿提交：** `.env`、`data.db`、`.feishu_token.json`、`.auth_sessions.json`
- **版本：** 单一来源 [`VERSION`](VERSION)；发版时同步 `index.html` 侧边栏与 `<title>`
- **标签（可选）：** `git tag v$(cat VERSION) && git push origin v$(cat VERSION)`

---

## 当前能力（摘要）

完整表格与版本号见 [`docs/FEATURES.md`](docs/FEATURES.md)。

| 模块 | 状态 |
|------|------|
| 目标 / 待办 | 已接 API · 飞书日历/任务 |
| 沟通 | 已接 API · IM + 邮件 |
| 资讯 | 已接 API · 沉淀知识库 |
| 知识库 | 已接 API · RAG · 飞书双向同步 |
| AI工作助手 | Demo · 计划接 RAG |
| 产出 | 已合并进知识库（`source_type=output`） |

已知缺口见 [`FEATURES.md`](docs/FEATURES.md) 与 [`ACCEPTANCE.md`](docs/ACCEPTANCE.md) §四。
