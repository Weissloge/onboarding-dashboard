# AI工作助手（◈ Chat 侧栏）

> **产品名：** **AI工作助手**（UI 统一，无空格）  
> **当前：v1.7.105** — 侧栏 **Hermes WebUI iframe**（同源 `/_hermes/` 反代 + embed 精简皮肤 + **登录后预加载**）。  
> **Hermes 要求：** `hermes-native` **≥ 0.3.62.32**（embed CSRF、`embed-login`、embed.css 精简 UI）。  
> **开发规范：** 改助手行为前先更新本文与 [`FEATURES.md`](./FEATURES.md)。

---

## 一、现状（v1.7.104）

| 能力 | 状态 |
|------|------|
| 侧栏 AI | ✅ **Hermes WebUI iframe**（`GET /api/assistant/embed` → 签名 URL） |
| 同源加载 | ✅ 浏览器走 `https://your-domain.example.com/_hermes/`（nginx 反代 bandwagon，避免直连海外 VPS） |
| 交互 | ✅ slash、thinking、tool、审批、Markdown（WebUI 原生 UI） |
| embed 精简 UI | ✅ 隐藏 Live2D、工作区选择、思考深度徽章（Hermes `embed.css`） |
| 侧栏宽度 | ✅ 默认 400px，**左缘拖动** 300–560px，`localStorage` 持久化 |
| 后台预加载 | ✅ 登录后 idle 预加载 iframe；**展开/收起只改显示**，不重复加载 |
| 持久 Hermes 会话 | ✅ `assistant_state` 绑定 `hermes_session_id`（`onboarding-assistant`） |
| 看板后台 skill | ✅ `hermes_client.run_headless_skill()`（经 `hermes_headless_guard` 自动审批/澄清） |
| 自建 SSE Chat 壳 | ❌ v1.7.97 起移除 |

**重置会话：** 连点助手标题 5 次 → `POST /api/assistant/reset`（重建 Hermes 会话并刷新 iframe）。

**入口与收起：**

| 位置 | 说明 |
|------|------|
| 右侧展开条 | 收起后面板时，屏幕右缘「助手」标签，点击展开 |
| 侧栏标题栏 | 贴纸 `section.ai` + 标题；↗ 新标签打开 Hermes；连点 5 次重置 |
| 侧栏左缘 | 拖动调整宽度 |
| 移动端顶栏 | 左侧按钮打开/关闭 Chat |

---

## 二、架构

```
用户打开看板并登录
        │
        ▼
（idle ~400ms）GET /api/assistant/embed → iframe 后台加载（面板可仍收起）
        │
        ▼
用户点击「助手」→ 仅 CSS 展开，Hermes 已就绪
        │  nginx 反代 → hermes.your-domain.example.com
        │  embed-login 自动鉴权；POST Origin = your-domain.example.com（CSRF 白名单）
        ▼
Hermes 持久 session_id（sqlite assistant_state）
```

后台结构化任务仍走 `hermes_client.run_headless_skill()`（每次**新开临时会话**，标题 `onboarding:<skill>@UTC时间戳`，**调一次 skill、拿结果**，跑完 delete；**自动审批/澄清**见 [`HERMES_HEADLESS_GUARD.md`](./HERMES_HEADLESS_GUARD.md)）。完整原则见 [`DEVELOPMENT.md` §四](./DEVELOPMENT.md#hermes-调用原则看板设计约束)。

**与侧栏分工：** 侧栏 iframe 内审批由用户手动点；后台 cron/分类/资讯等 **不** 走 guard 以外的自定义 SSE 逻辑。

**Hermes 主站侧栏（≥ 0.3.62.35）：** 标题以 `onboarding:` 开头或名为 `onboarding-assistant` 的会话**默认隐藏**；侧栏底部可点 **「显示看板相关会话（N）」** 展开。iframe embed 不受影响（侧栏本身隐藏）。

历史 Untitled / 无时间戳的看板会话：在 volc ECS 上执行  
`python3 scripts/tag_onboarding_hermes_sessions.py`（加 `--dry-run` 预览）。

**环境变量（看板 `.env`）：**

```bash
HERMES_BASE_URL=https://hermes.your-domain.example.com
HERMES_PASSWORD=…                    # API 登录 + 默认 embed 签名密钥
# HERMES_EMBED_KEY=…               # 可选；与 Hermes 侧保持一致
# HERMES_EMBED_PUBLIC_BASE=…       # 可选；默认 ONBOARDING_PUBLIC_URL/_hermes
# ONBOARDING_PUBLIC_URL=https://your-domain.example.com
# HERMES_ASSISTANT_DISABLED=1
```

**Hermes 侧（bandwagon `.env`）：**

```bash
HERMES_EMBED_ORIGINS=https://your-domain.example.com,http://127.0.0.1:8000
# v0.3.62.32+：同时用于 CSP frame-ancestors 与 CSRF（iframe 内 POST /api/chat/start）
```

**nginx（volc ECS）：** `deploy/nginx-onboarding.conf` — `location ^~ /_hermes/` 反代 Hermes。

---

## 三、Skill 路由（助手）

在 **WebUI iframe 内**直接使用 Hermes slash，例如 `/onboarding-board-assistant 列出待办`、`/onboarding-intel-sync`。  
Skill 列表与线上一致，见 Hermes Skills 面板。

| Skill | 用途 |
|-------|------|
| `onboarding-board-assistant` | 看板查改 |
| `onboarding-intel-sync` | 资讯同步 |
| `onboarding-intel-summarize` | 资讯摘要 |
| `onboarding-kb-summarize` | 知识库简介 |

**规划（讨论中）：** 场景 Chip、会话 bootstrap 自动挂 board-assistant、当前 Tab 上下文注入 — 见 Phase 2 路线图。

---

## 四、Hermes 全站 skill 一览

| Skill | 调用方 |
|-------|--------|
| `onboarding-communication-purpose` | 飞书沟通分类 |
| `onboarding-email-enrich` | 邮件摘要 |
| `onboarding-intel-sync` | 资讯策展 cron |
| `onboarding-intel-official-search-one` | 官网并行搜索 |
| `onboarding-intel-summarize` | 资讯中文摘要 |
| `onboarding-kb-summarize` | 知识库简介 + 标签 |
| `onboarding-board-assistant` | 右侧 AI工作助手（WebUI 内） |

Hermes 侧权威副本：`hermes-native/skills/onboarding/`（`seed-runtime-overlay.sh` 同步）。

---

## 五、API

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/assistant/embed` | 返回 `{url, session_id}` 供 iframe 加载 |
| POST | `/api/assistant/reset` | 删除并重建 Hermes 会话 |
| POST | `/api/assistant/chat` | ⚠️ v1.7.97 起侧栏不再调用；保留供脚本/回退 |
| GET | `/api/assistant/history` | ⚠️ v1.7.97 起侧栏不再调用 |
| POST | `/api/assistant/approval/respond` | ⚠️ 审批在 WebUI iframe 内处理 |

---

## 六、验收

| # | 场景 | 预期 |
|---|------|------|
| A1 | 打开看板首页 | React 正常挂载（非整页黑屏），见 v1.7.103 Babel 锁定 |
| A2 | 展开侧栏 AI | iframe 加载 Hermes Chat，无空白/502 |
| A3 | 发送一条消息 | 无 403；SSE 流式回复 |
| A4 | 输入 `/onboarding-board-assistant 列出待办` | WebUI 内 slash 生效 |
| A5 | 拖动侧栏左缘 | 宽度变化，刷新后保留 |
| A6 | 连点标题 5 次 | toast 重置成功，iframe 刷新 |
| A7 | 未配 `HERMES_PASSWORD` | 侧栏提示无法生成 embed URL |

```bash
curl -sS -b "onboarding_session=…" "$BASE/api/assistant/embed" | jq .
curl -sS -o /dev/null -w "%{http_code}\n" "$BASE/_hermes/health"
```

---

## 七、后续（Phase 2+）

| 阶段 | 能力 | 状态 |
|------|------|------|
| Phase 2a | 场景 Chip（查待办 / 当前页 / 沉淀 KB） | 讨论中 |
| Phase 2b | embed 会话 bootstrap：默认 board-assistant + 看板快照 | 讨论中 |
| Phase 3 | `kb_search` tool → `GET /api/knowledge/search` | ⏳ |
| Phase 4 | 沟通 / 资讯只读摘要 tool | ⏳ |

---

## 八、相关文档

- [`HERMES_HEADLESS_GUARD.md`](./HERMES_HEADLESS_GUARD.md) — 后台 Agent 自动审批/澄清（cron、分类、资讯等）  
- [`FEATURES.md`](./FEATURES.md) — 功能清单 § AI工作助手  
- [`TROUBLESHOOTING.md`](./TROUBLESHOOTING.md) §7.5 — 黑屏 / 403 / embed 排查  
- [`USER_ACTIONS.md`](./USER_ACTIONS.md) §二 — Hermes 部署与 skill 同步  
- [`hermes-native` 集成说明](https://github.com/naive-white-expert/hermes-native/blob/main/docs/project/onboarding-dashboard-integration.md)
