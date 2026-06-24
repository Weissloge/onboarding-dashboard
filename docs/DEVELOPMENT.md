# 开发规范与工作流

> **适用：** 本仓库一切功能开发、Bug 修复、文档与发布。  
> **原则：** 先概念、后代码；先文档、后提交；部署必验收。

---

## 一、文档分工（读什么、写什么）

| 文档 | 何时读 | 何时写 |
|------|--------|--------|
| **本文** | 每次动手前 | 流程/规范变更时 |
| [`DOMAIN_MODEL.md`](./DOMAIN_MODEL.md) | 改字段、枚举、API 语义、UI 概念 | **先于代码**更新实体字典与 §三 规范 |
| [`FEATURES.md`](./FEATURES.md) | 看已实现能力、路线图 | 新功能 / 状态变化时 |
| 模块 `docs/*.md` | 改对应模块 UI 或业务规则 | 与代码同期更新（如 COMMUNICATION、KNOWLEDGE） |
| [`CHANGELOG.md`](../CHANGELOG.md) | 查历史 | 每次发布前 |
| [`ACCEPTANCE.md`](./ACCEPTANCE.md) | 部署后验收 | 新增验收项时 |
| [`USER_ACTIONS.md`](./USER_ACTIONS.md) | OAuth、Hermes、一次性运维 | 新增需人工操作时 |
| [`TROUBLESHOOTING.md`](./TROUBLESHOOTING.md) | 线上/本地故障、验收失败 | 新增常见故障模式与命令时 |

**不要**在 README 里重复维护功能清单或字段字典；README 只链到上述文档。

### 文档维护（写 doc 时）

| 原则 | 说明 |
|------|------|
| **归位，不堆叠** | 新内容并进**已有文档的对应章节**，不要为一条规范在 README 新开一节或给 SOP 加「第 0 步」 |
| **README = 入口** | 索引、摘要、链接；8 步流程只保留步骤表，细节在本文 |
| **先搜后写** | 扩写前 grep / 读目录，能改子节就不要新开顶级 § |
| **一步一文档** | 功能 → FEATURES；概念 → DOMAIN_MODEL；故障 → TROUBLESHOOTING；运维 → USER_ACTIONS |

**改文档时的最小流程：**

1. 确定内容类型（规范 / 功能 / 概念 / 排查 / 运维）
2. 打开上表对应文档，找到已有 §，在**该 § 内**增补或修订
3. README 仅更新索引行或步骤表**一句指向**（若读者需要发现它）
4. 本文 §六 变更记录记一笔（不必 bump 页面 VERSION）

Agent 持久约束见 [`.cursor/rules/docs-maintenance.mdc`](../.cursor/rules/docs-maintenance.mdc)。

---

## 二、标准工作流（8 步）

```
① 读规范 → ② 定概念/功能 → ③ 改代码 → ④ 本地验证
    → ⑤ 更新文档 → ⑥ 提交 Git → ⑦ 部署服务器 → ⑧ 线上验证
```

### ① 读规范

- 通读本文 + [`DOMAIN_MODEL.md`](./DOMAIN_MODEL.md) 相关章节。
- 若改某模块，打开对应 `docs/COMMUNICATION.md` / `KNOWLEDGE.md` / …
- 若改 UI 图标，读 [`ICON_LIBRARY.md`](./ICON_LIBRARY.md)。
- 若改前端组件或交互，读 **③ 前端 UI 与资源**（Ant Design 文档 + 异步交互约定）。

#### 多人协作与 Git 分支

> 避免多人同时改同一仓库时串代码、互相覆盖、或未完结分支被合入生产。**动手写代码前**在本步完成开分支。

| 原则 | 说明 |
|------|------|
| **先拉分支，再写代码** | 不在主集成分支上直接做功能开发 |
| **一事一分支** | 一个分支只做一件事（一个功能 / 一个 Bug / 一轮文档整理） |
| **各做各分支** | 发现仓库里已有他人分支时，**自己另开分支**，不要先把别人的 WIP 合进来 |
| **完结再合** | 只有分支自测通过、文档齐、Review 认可后，才合并进集成线 |
| **合并后删远程分支** | 合入 `main` 后删除对应 `feature/*` / `fix/*` 远程分支；长期落后的 WIP 分支及时清理，避免误合并 |
| **集成线再部署** | 生产只从**已合并的集成分支**部署，不从个人 WIP 分支直接 `deploy_prod.sh` |

**主集成分支：** 以 GitHub 团队约定的默认分支为准（常见为 `main`；合并前 `git fetch` 确认）。

**开分支：**

```bash
git fetch origin
git checkout <主集成分支>
git pull origin <主集成分支>
git checkout -b feature/简短描述   # 或 fix/、docs/
```

命名：`feature/`、`fix/`、`docs/` + 短描述；**避免**共用 `dev`、`test`。

**开发中：** 定期 `git push -u origin feature/…`；集成线有更新时在本分支 `rebase` 或 `merge` origin/集成线。与队友改同一文件（`index.html`、`server.py` 等）前先沟通，错开模块。

**可合并（完结）** 需：④ 本地验证通过；⑤ 文档齐；push + Review；已与集成线同步且无他人 WIP 混入。**禁止：** merge 他人进行中分支、替他人 merge、对集成线 `push --force`。合并方式：PR 或本地 merge 后 push（团队约定）。

**合并后清理分支（必做）：**

PR / merge 进 `main` 且部署验收通过后，删除已完结的远程功能分支，避免他人误 checkout、误 merge 旧代码：

```bash
git fetch origin --prune
git push origin --delete feature/简短描述   # 或 fix/、docs/
git branch -d feature/简短描述              # 删本地同名分支（可选）
```

**定期巡检：** `git branch -r` 查看远程；若某分支落后 `main` 很多 commit（如 50+）且功能已在主线，应删除而非继续在其上开发。历史 `cursor/*` 自动化分支在合入 `main` 后一律清理（2026-06 已清空）。

**勿删：** `main`（或团队约定的默认集成线）。

**多人部署：** PR 合并后**约定一人**执行 `./scripts/deploy_prod.sh`；部署完成前其他人勿向集成线推未验证提交。

**检查清单 — 开工前：** `git fetch` 开自己的分支；看过远程相关 `feature/*`；读过 DOMAIN_MODEL / 模块 doc。**合并前：** 文档与代码一致；未依赖他人 WIP；Review 通过。**合并后：** 远程功能分支已删；本地 `git fetch --prune`。**部署前：** 已在集成线；`verify_release.sh` + `browser_smoke.sh`。

### ② 定概念 / 设计功能

- 在 [`FEATURES.md`](./FEATURES.md) 确认范围：新增、增强还是修复；是否影响路线图。
- **改 API 字段或枚举：** 先在 `DOMAIN_MODEL.md` 写清字段名、合法值、UI 文案（禁止 UI 与后端混用字段名，见 DOMAIN_MODEL §3.1）。
- **改模块行为：** 在模块 doc 写清 UI 规则（如沟通四行卡片、知识库分类平铺）。

### ③ 改代码

**前置：** 已在 **①** 从集成线拉出 **自己的功能分支**；不在共享分支上直接开发。

| 层级 | 主要文件 |
|------|----------|
| 前端 | `index.html`（单页 React） |
| API | `server.py` |
| 业务 / 同步 | `*_client.py`、`sync_runner.py`、`communication_*.py` |
| 静态资源 | `static/`（含 `icon-library/`） |
| 脚本 / 定时 | `scripts/`、`deploy/` |

约定：

- 最小 diff，匹配现有命名与 Chip / TierBlock UI 模式。
- 版本号单一来源：[`VERSION`](../VERSION) + `index.html` 侧边栏 `v*` **必须一致**（发版时）。
- **勿提交：** `.env`、`data.db`、`.feishu_token.json` 等（见 README §安全）。

#### 前端 UI 与资源

| 资源 | 版本 / 位置 | 官方文档 |
|------|-------------|----------|
| **Ant Design** | v5（`index.html` CDN，`ConfigProvider` + darkAlgorithm） | [组件总览](https://ant.design/components/overview-cn/) · [Modal](https://ant.design/components/modal-cn/) · [Form](https://ant.design/components/form-cn/) · [Message](https://ant.design/components/message-cn/) |
| **React** | 18 UMD（CDN） | [react.dev](https://react.dev/) |
| **dayjs** | CDN（DatePicker 依赖） | [day.js.org](https://day.js.org/) |
| **贴纸图标库** | `static/icon-library/` + `icon-library.js` | [`ICON_LIBRARY.md`](./ICON_LIBRARY.md) |

**约定：**

- 新 UI **只用 Ant Design** 现有组件（Button / Modal / Form / Select / Tag…），勿引入第二套组件库。
- 模块导航、层级标题、Chip 图标用 `<Sticker id="…" />`；ID 与 `ICON_SZ` 尺寸见 ICON_LIBRARY。
- **异步交互标准：** 提交按钮 `loading` + 请求期间禁用关闭；成功 `message.success` 后**关闭弹窗**；失败 `message.error` 并保持表单。禁止无反馈的静默提交（资讯沉淀、飞书导出等同理）。

**改 UI 时** 在 **①** 除 ICON_LIBRARY 外，按需查阅上表 Ant Design 文档。

### ④ 本地验证

```bash
# 根目录
DB_PATH=./data.db python3 -m uvicorn server:app --host 0.0.0.0 --port 8000
# 浏览器 http://localhost:8000
```

- 知识库向量：`pip install -r requirements-kb.txt`，`.env` 设 `EMBEDDING_MODE=local`。
- 改后端路由或 DB 迁移时，手动走一遍相关 API。
- 改 UI 时，至少切换相关 hash 路由（`#goals` `#todos` `#communication` `#intel` `#knowledge`）。

### ⑤ 更新文档

**每次发版至少：**

1. [`CHANGELOG.md`](../CHANGELOG.md) — 用户可见变更
2. [`VERSION`](../VERSION) + `index.html` 标题与侧边栏角标
3. [`docs/FEATURES.md`](./FEATURES.md) — 若功能/状态变化
4. 相关模块 `docs/*.md` — 若行为变化
5. [`DOMAIN_MODEL.md`](./DOMAIN_MODEL.md) — 若字段/概念变化
6. [`docs/ACCEPTANCE.md`](./ACCEPTANCE.md) — 若新增验收项

**仅文档整理**（不改代码）：可只改 `docs/` + README，不必 bump 页面版本。

### ⑥ 提交 Git

**仍在自己的功能分支上**（见 **①**），不要直接向主集成分支堆未 Review 的提交。

```bash
git status
git add <相关文件>   # 勿 add .env / data.db / token
git commit -m "简明说明 why"
git push -u origin feature/简短描述   # 首次；之后 git push
```

提交信息：说清 **为什么**，一句为主。  
按 **①** 合并规则合入集成线；**完结并合并后**再执行 **⑦** 部署。

### ⑦ 部署服务器

```bash
./scripts/deploy_prod.sh
```

- 目标：`YOUR_SERVER_IP:/opt/onboarding-dashboard`
- **不会**覆盖生产 `data.db`、`.env`、飞书 token。
- 长任务（如 `feishu_doc_sync.py --reconcile`）在服务器上用 `nohup`，勿依赖 SSH 长连接。

### ⑧ 线上验证

```bash
./scripts/verify_release.sh
./scripts/browser_smoke.sh
# 生产：BASE_URL=https://your-domain.example.com ONBOARDING_AUTH_PASSWORD=… …
```

再按 [`ACCEPTANCE.md`](./ACCEPTANCE.md) 手工勾选相关项（沟通、知识库、飞书同步等）。

**从排查切入：** 若由 [`TROUBLESHOOTING.md`](./TROUBLESHOOTING.md) 定因并已确认修改预期，在本 §二 从对应步骤接上（通常 ② 定概念或 ③ 改代码），勿跳过 ① 开分支与 ⑤–⑧ 文档/验收。

---

## 三、发布检查清单（可复制）

- [ ] 已在独立分支完成开发，且 **已合并进集成线**（多人时见 **§二 ①**）
- [ ] DOMAIN_MODEL / 模块 doc 已与代码一致
- [ ] FEATURES 状态已更新
- [ ] CHANGELOG + VERSION + index.html 角标一致
- [ ] 本地跑通相关页面
- [ ] `git push` 完成
- [ ] `deploy_prod.sh` 成功，`onboarding-api` active
- [ ] `verify_release.sh` + `browser_smoke.sh` 通过
- [ ] ACCEPTANCE 相关行已勾选

---

## 四、架构速查（改代码时）

```
浏览器 index.html
       │  REST /static
       ▼
server.py (FastAPI)
       ├── SQLite data.db
       ├── feishu_* / email_* / intel_* / knowledge_*
       ├── memory_capture.py → Memory Gateway L0（v1.7.138+）
       ├── embedding_openai_api.py → POST /v1/embeddings（v1.7.138+）
       ├── hermes_client.py · hermes_headless_guard.py · assistant_service.py（Hermes skill / AI助手）
       └── sync_runner（后台 IM / 邮件 / 飞书文档）
```

| 模块 | 路由 | 后端入口 |
|------|------|----------|
| 目标 / 待办 | `#goals` `#todos` | `server.py` goals/todos 路由 |
| 沟通 | `#communication` | `feishu_im_client.py`、`email_client.py` |
| 资讯 | `#intel` | `intel_client.py`、`intel_hermes.py` |
| 知识库 | `#knowledge` | `knowledge_client.py`、`feishu_doc_client.py` |
| AI工作助手 | 右侧 Chat | `assistant_service.py` → `hermes_client`（见 [`AI_ASSISTANT.md`](./AI_ASSISTANT.md)） |

API 索引见 [`FEATURES.md` §四](./FEATURES.md) 与 [`README.md`](../README.md)。

### Hermes 调用原则（看板设计约束）

> **唯一例外：** AI 工作助手侧栏（iframe 持久会话，用户手动对话与审批）。  
> 细节见 [`AI_ASSISTANT.md`](./AI_ASSISTANT.md)、[`HERMES_HEADLESS_GUARD.md`](./HERMES_HEADLESS_GUARD.md)。

**凡看板 Python 自动触发的 Hermes Agent 任务，一律走「调一次 skill → 拿结果」模式，禁止多轮对话。**

| 维度 | 后台任务（默认） | 侧栏 AI 工作助手（例外） |
|------|------------------|--------------------------|
| 入口 | `hermes_client.run_headless_skill()` | Hermes WebUI iframe / `stream_chat_events` |
| 会话 | 临时 `onboarding:<skill>@UTC`，跑完 delete | 持久 `onboarding-assistant` |
| 指令 | slash 引用 `/onboarding-<skill> …` + 单行 JSON 输入 | 用户自然语言，可多轮 |
| 审批/澄清 | `hermes_headless_guard` 自动处理 | 用户在 iframe 内手动点 |
| 返回值 | 解析 skill 输出 JSON / 文本，写库或发消息 | 展示在 Chat UI |

**标准调用链（与资讯 cron / 摘要一致）：**

```
业务模块（cron / sync / webhook）
    → run_headless_skill("onboarding-<skill>", instruction)
    → 新开临时 session → chat_once（SSE）→ headless_guard 自动审批
    → 取 answer → 本模块 parse → 写库 / 发飞书
    → delete session
```

**各模块 skill 对照：**

| 模块 | Python 入口 | Skill |
|------|-------------|-------|
| 资讯同步 | `intel_hermes.run_intel_sync_v3` | `onboarding-intel-sync` |
| 资讯摘要 | `intel_summarize.summarize_via_hermes` | `onboarding-intel-summarize` |
| 官网补扫 | `intel_agent_search`（Path A，默认关） | `onboarding-intel-official-search-one` |
| 飞书沟通分类 | `communication_classifier._run_hermes_prompt` | `onboarding-communication-purpose` |
| 咨询自动回复 | `communication_auto_reply.generate_draft_via_hermes` | `onboarding-communication-auto-reply` |
| 邮件 enrich | `email_classifier._run_hermes_enrich` | `onboarding-email-enrich` |
| 知识库摘要 | `knowledge_summarize.summarize_via_hermes` | `onboarding-kb-summarize` |

**新增后台 Hermes 能力时：**

1. 在 `skills/` 与 hermes-native 增加对应 skill（slash 名 `onboarding-*`）
2. Python **只**调 `run_headless_skill`，不要自建 SSE、不要 `new_session` + 多轮 `chat`
3. 输入/输出优先 **一行 JSON**；失败时本模块规则兜底
4. 需要专用 clarify 模板时传 `context_suffix=…`（见 headless guard 文档）

**禁止：**

- 后台任务走 `stream_chat_events` 或持久会话多轮追问
- 在业务模块里复制 Hermes SSE / 审批逻辑（统一经 `hermes_headless_guard`）
- 把 SKILL.md 全文塞进 prompt（只发 slash 引用，由 Hermes 注入 skill）

---

## 五、常见禁忌

1. **未改 DOMAIN_MODEL 就改 API 字段** — 前后端与文档漂移。
2. **README 堆功能清单或堆 SOP 步骤** — 功能进 FEATURES；规范并进 DEVELOPMENT 对应 §，勿加「第 0 步」。
3. **生产 deploy 覆盖 db/env** — 只用 `deploy_prod.sh`。
4. **SSH 前台跑 reconcile 数小时** — 易断线；用 `nohup` 或 cron。
5. **跳过 browser_smoke** — UI 回归曾数次漏掉 Hooks 顺序等问题。
6. **在主集成分支上直接开发** — 必须先开分支（§二 ①）。
7. **合并他人未完结分支 / 强推集成线** — 易串代码、覆盖他人工作。
8. **从 WIP 分支直接部署生产** — 只部署已合并的集成线。

---

## 六、变更记录

| 版本 | 说明 |
|------|------|
| 1.5 | §二 ① 合并后删除远程功能分支 + 定期清理落后 WIP 分支 |
| 1.3 | §一 文档维护原则；Git 分支并入 §二 ①（不再独立 §）；README 保持 8 步 |
| 1.2 | 链到 [`TROUBLESHOOTING.md`](./TROUBLESHOOTING.md)；排查定因后跳回本 §二 |
| 1.1 | 多人协作与 Git 分支规范（初版独立 §，已并入 ①） |
| 1.0 | 初版：8 步工作流 + 文档分工 + 发布清单 |
