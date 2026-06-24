# 问题排查指南

> **适用：** 线上/本地页面异常、同步失败、部署后验收不通过。  
> **原则：** 先索引、再定模块读代码；**定因并确认修改预期后**再跳回 [`DEVELOPMENT.md`](./DEVELOPMENT.md) 开发流程；最后验证闭环。

**相关文档：** [`USER_ACTIONS.md`](./USER_ACTIONS.md)（OAuth、Hermes、一次性运维） · [`ACCEPTANCE.md`](./ACCEPTANCE.md)（发布验收） · [`DEVELOPMENT.md`](./DEVELOPMENT.md)（开发与发布流程）

---

## 一、排查闭环流程

排查不是「查完日志就改代码」，而是一条与开发 SOP **衔接** 的链路：

```
  描述现象
      ↓
  ① 读索引 / 跑脚本 ──→ 已解决（运维·配置）──→ ⑤ 验证闭环 → 结束
      ↓ 未解决
  ② 定功能模块 → 读模块 doc + DOMAIN_MODEL + 代码
      ↓
  ③ 定因 → 确认修改预期（与用户或书面自洽）
      ↓
  ④ 跳回 DEVELOPMENT 主流程（②–⑧，含 ① 开分支）
      ↓
  ⑤ 验证闭环 ──→ 仍失败 → 回到 ① 或 ②（不要盲 deploy）
```

### ① 读索引、跑脚本

1. 写清 **现象**：哪个页面 / 哪条 API / 期望 vs 实际 / 本地还是生产。
2. 查 **[§二 现象索引](#二现象索引)**，跳进对应场景 §。
3. 跑通用诊断（能区分「服务挂了」还是「单模块逻辑问题」）：

```bash
BASE_URL=https://your-domain.example.com ONBOARDING_AUTH_PASSWORD=… ./scripts/verify_release.sh
BASE_URL=https://your-domain.example.com ONBOARDING_AUTH_PASSWORD=… ./scripts/browser_smoke.sh
```

生产补充：

```bash
ssh root@YOUR_SERVER_IP
systemctl is-active onboarding-api
journalctl -u onboarding-api -n 80 --no-pager
tail -n 50 /var/log/onboarding-feishu-sync.log
```

**若本步已解决**（重启服务、重授权 OAuth、补 `.env`、清缓存等）：直接做 **⑤**，不必改代码。

### ② 定模块，读文档与代码

索引/scenario 仍对不上，或怀疑 **业务逻辑 / 字段 / UI** 问题时，**先定模块再读代码**，不要全仓库乱搜。

| 功能模块 | UI 路由 | 先读文档 | 主要代码 |
|----------|---------|----------|----------|
| 目标 | `#goals` | [`DOMAIN_MODEL.md`](./DOMAIN_MODEL.md) §2.1 | `server.py` goals 路由 |
| 待办 | `#todos` | DOMAIN_MODEL §2.2 | `server.py` todos；`feishu_client.py`；`scripts/feishu_*_sync.py` |
| 沟通 | `#communication` | [`COMMUNICATION.md`](./COMMUNICATION.md) | `feishu_im_client.py`、`email_client.py`、`communication_*.py` |
| 资讯 | `#intel` | [`INTEL.md`](./INTEL.md) | `intel_client.py`、`intel_hermes.py`、`intel_agent_search.py` |
| 知识库 | `#knowledge` | [`KNOWLEDGE.md`](./KNOWLEDGE.md) | `knowledge_client.py`、`feishu_doc_client.py`、`sync_runner.py` |
| AI工作助手 | 侧栏 Chat | [`AI_ASSISTANT.md`](./AI_ASSISTANT.md) | `index.html` ChatPanel |
| 跨模块 / 基础设施 | — | [`DEVELOPMENT.md` §四](./DEVELOPMENT.md#四架构速查改代码时) | `server.py`、`sync_runner.py`、`index.html` |
| 发布 / 版本 / 502 | — | 本文 §十一、§十二 | `scripts/deploy_prod.sh`、`VERSION`、`index.html` |

**读代码顺序建议：** 模块 doc 行为规则 → DOMAIN_MODEL 字段语义 → `server.py` 对应路由 → `*_client.py` / 同步脚本 → 前端 `index.html` 对应 hash 区块。

**API 快速探测：** [`FEATURES.md` §四](./FEATURES.md) API 索引；浏览器 Network 或 `curl` 复现请求。

### ③ 定因，确认修改预期

定位到可能根因后，**先停在这里**，再决定要不要改代码。

1. **归类**

| 类型 | 典型处理 | 是否进开发 SOP |
|------|----------|----------------|
| 纯运维 | 重启、cron、SSH 断线重跑 | 通常只 **⑤**；必要时 [`USER_ACTIONS.md`](./USER_ACTIONS.md) |
| 配置 | `.env`、OAuth 重授权、IMAP/Hermes 地址 | **USER_ACTIONS** + **⑤** |
| 代码 Bug | 逻辑错误、回归、API 500 | **④ 全流程** |
| 规范/需求不符 | 字段语义、UI 规则与 DOMAIN_MODEL 不一致 | **④ 从 DEVELOPMENT ② 定概念** |

2. **写清结论（给自己或 Issue）**  
   - 根因一句话  
   - 建议改法 + 影响文件  
   - 是否动 `DOMAIN_MODEL` / 是否发版  

3. **确认修改预期**  
   - **多人 / 有用户在场：** 说明现象与根因，确认「改什么、不改什么、是否部署」后再动手。  
   - **单人维护：** 在 commit 消息或笔记里写清预期，等价于自确认。  
   - **未确认前不要：** 直接改代码、merge、deploy。

### ④ 跳回开发流程（DEVELOPMENT §二）

确认要改代码或改规范后，**离开排查文档，进入主 SOP**：[「标准工作流（8 步）」](./DEVELOPMENT.md#二标准工作流8-步)

| 从排查带过来的结论 | 建议接入步骤 |
|--------------------|--------------|
| 任何代码/文档变更 | **①** 开功能分支（若尚未开） |
| 字段/UI 语义要定 | **②** 定概念 → 更新 DOMAIN_MODEL / 模块 doc |
| Bug 范围已明确 | **③** 改代码 → **④** 本地验证 |
| 发版 | **⑤** 文档 → **⑥** Git → **⑦** deploy → **⑧** 验收 |

排查阶段读过的模块 doc **不要跳过** DEVELOPMENT ②：该更新的概念文档仍要先写再改代码。

### ⑤ 验证闭环

与 DEVELOPMENT **⑧** 相同，也是排查的**出口**：

```bash
./scripts/verify_release.sh
./scripts/browser_smoke.sh
# 按需：ACCEPTANCE.md 相关手工项
```

| 结果 | 下一步 |
|------|--------|
| 全绿 + 现象消失 | 结束；若为新故障模式，在本文对应场景 § 补一句（见 [DEVELOPMENT §一 文档维护](./DEVELOPMENT.md#文档维护写-doc-时)） |
| 仍 FAIL | 回到 **①** 或 **②**，带着新日志/新现象；避免未定位再次 deploy |
| 仅生产异常 | 对比 VERSION、集成线 commit、是否从 WIP 分支部署 |

---

## 二、现象索引

| 现象 | 第一步 |
|------|--------|
| 页面打不开 / 502 / 白屏 | §三 服务与网络 |
| 登录失败 / API 401 | §四 认证 |
| 飞书日历/任务/IM/文档不同步 | §五 飞书 OAuth 与同步 |
| 邮件 Tab 空 / 不更新 | §六 邮件 IMAP |
| 沟通分类/关联不对 | §七 Hermes |
| 知识库搜索无结果 / 飞书文档未入库 | §八 知识库 |
| 部署后版本不对 / 功能未生效 | §九 发布与版本 |
| 浏览器控制台 `ReferenceError` / 菜单切换黑屏 | §十 前端 UI |
| 仅 **资讯** Tab（`#intel`）黑屏 | §十 前端 UI（`formatDate` 未定义，v1.7.130 已修） |
| 本地 `uvicorn` 起不来 | §十三 本地开发 |

**通用诊断（流程 ①，本地或生产均可）：**

```bash
# API 冒烟（含各 sync 端点）
BASE_URL=https://your-domain.example.com ONBOARDING_AUTH_PASSWORD=… ./scripts/verify_release.sh

# 浏览器 UI 回归
BASE_URL=https://your-domain.example.com ONBOARDING_AUTH_PASSWORD=… ./scripts/browser_smoke.sh
```

生产机上额外检查：

```bash
ssh root@YOUR_SERVER_IP
systemctl is-active onboarding-api
journalctl -u onboarding-api -n 80 --no-pager
tail -n 50 /var/log/onboarding-feishu-sync.log
```

---

## 三、服务与网络

### 症状

- 浏览器无法访问 `https://your-domain.example.com`
- 间歇性 **502 Bad Gateway**
- `verify_release.sh` 大量 HTTP `000` 或超时

### 排查

```bash
# 生产
ssh root@YOUR_SERVER_IP
systemctl status onboarding-api
journalctl -u onboarding-api -n 100 --no-pager
```

| 检查项 | 正常 | 异常时 |
|--------|------|--------|
| `systemctl is-active onboarding-api` | `active` | `systemctl restart onboarding-api`；仍失败则看 journal 栈 trace |
| 端口监听 | `ss -lntp \| grep 8000` 有进程 | 启动失败：常见 `.env` 语法错误、依赖缺失 |
| 502 但 systemd active | API 进程卡住 | 曾见于 IM 同步长时间占 SQLite 锁；重启服务；长期方案见 CHANGELOG IM sync commit 释放锁 |
| 刚 deploy 后异常 | — | 确认 `deploy_prod.sh` 末尾 restart 成功；**勿**手动覆盖 `data.db` / `.env` |

### 本地

```bash
DB_PATH=./data.db python3 -m uvicorn server:app --host 0.0.0.0 --port 8000
# 另开终端
curl -s http://localhost:8000/api/stats | head
```

---

## 四、认证

### 症状

- 登录页密码正确仍失败
- `verify_release.sh`：`POST /api/auth/login` 非 200
- 已登录但 API 返回 `401 Authentication required`

### 排查

| 原因 | 处理 |
|------|------|
| 密码与服务器 `.env` 不一致 | 生产：`/opt/onboarding-dashboard/.env` 中 `ONBOARDING_AUTH_PASSWORD`；本地：项目根 `.env` |
| 未带 Cookie 调 API | 浏览器正常登录即可；脚本需 `ONBOARDING_AUTH_PASSWORD=…` 或先 `POST /api/auth/login` |
| 本地未设密码但生产有 | 本地 `.env` 补上相同变量，或 unset 后关闭认证（仅本地） |

```bash
curl -s -X POST "$BASE_URL/api/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{"password":"YOUR_PASSWORD"}' -c /tmp/ob.cookies -w "\nHTTP %{http_code}\n"
curl -s -b /tmp/ob.cookies "$BASE_URL/api/stats"
```

---

## 五、飞书 OAuth 与同步

### 症状

- `POST /api/sync/feishu*` 返回 **400** + `Feishu user OAuth not configured`
- 同步 200 但数据不更新
- 日志含 `invalid_grant`、`refresh_token`、`20064`
- IM sync：`feishu-im returned 200 but all chats failed`

### 排查清单

| # | 检查 | 命令 / 位置 |
|---|------|-------------|
| 1 | refresh token 在 `.env` | 生产 `/opt/onboarding-dashboard/.env` → `FEISHU_USER_REFRESH_TOKEN` |
| 2 | token 缓存文件 | `/opt/onboarding-dashboard/.feishu_token.json` 存在且可读 |
| 3 | 应用权限 | 飞书开放平台 → 应用 → 权限（日历/任务/IM/云文档 scope） |
| 4 | cron 在跑 | `/etc/cron.d/onboarding-feishu-sync` |
| 5 | 同步日志 | `tail -f /var/log/onboarding-feishu-sync.log` |

### refresh_token 失效（最常见）

飞书 **refresh_token 单次轮换**；并发刷新或旧 token 被覆盖会导致 `invalid_grant`。

```bash
# 本地执行，写回生产 .env 并 restart（推荐）
./scripts/feishu_reauth_im.sh
```

或手动：`python3 scripts/feishu_oauth_setup.py`，将输出的 `FEISHU_USER_REFRESH_TOKEN` 写入生产 `.env`，再 `systemctl restart onboarding-api`。

### 各 sync 端点速查

```bash
BASE_URL=https://your-domain.example.com
for ep in feishu feishu-calendar feishu-tasks feishu-im feishu-docs; do
  echo "=== $ep ==="
  curl -s -X POST "$BASE_URL/api/sync/$ep" -b /tmp/ob.cookies | head -c 400
  echo
done
```

| 模块 | 脚本 / cron | 备注 |
|------|-------------|------|
| 任务 | `feishu_task_sync.py` · 每 5 min | 待办 ↔ 飞书任务 |
| 日历 | `feishu_calendar_sync.py --reconcile` · 每 2 h | 日程 ↔ 待办 ddl |
| IM | `feishu_im_sync.py --reconcile` · 每 2 h | 沟通 Tab |
| 云文档 | `feishu_doc_sync.py` · 每 2 h；`--reconcile` 每天 04:00 | 知识库；**勿 SSH 前台跑 reconcile 数小时** |

### 日历/待办专项

- 删看板待办后飞书日程仍在 → 查 `feishu_calendar_id` 是否关联；Agent 日历日程需 tenant token 删除（见 [`ACCEPTANCE.md`](./ACCEPTANCE.md) §二）
- 冬马/Agent 日历孤儿日程 → `feishu_purge_orphan_events.py --apply`（见 [`USER_ACTIONS.md`](./USER_ACTIONS.md)）

---

## 六、邮件 IMAP

### 症状

- 沟通 · 邮件 Tab 始终为空
- `POST /api/sync/email` 非 200

### 排查

配置见 [`USER_ACTIONS.md` §九](./USER_ACTIONS.md)（Gmail / QQ IMAP）。

| 检查项 | 说明 |
|--------|------|
| `.env` 邮箱变量 | `EMAIL_*` / QQ、Gmail 各自账号密码或 app password |
| email cron | `/etc/cron.d/onboarding-email-sync` |
| IDLE（可选） | `systemctl is-active onboarding-email-idle` |

```bash
curl -s -X POST "$BASE_URL/api/sync/email" -b /tmp/ob.cookies
```

---

## 七、Hermes（沟通分类 / 关联）

Hermes 在 **bandwagon** VPS，与看板 **不同机**。看板只调 `HERMES_BASE_URL`（默认 `https://hermes.your-domain.example.com`）。

### 症状

- 沟通卡片无 purpose chip / 无待办·目标关联
- 分类长时间 pending

### 排查

| 检查项 | 生产 `.env` |
|--------|-------------|
| `HERMES_BASE_URL` | 可达 HTTPS |
| `HERMES_PASSWORD` | 与 Hermes 实例一致 |

```bash
# 服务器上（需已配置 .env）
cd /opt/onboarding-dashboard
python3 scripts/classify_communication.py --hermes-only --limit 3
```

Hermes 宕机时：沟通数据仍在，仅分类/关联延迟；恢复 Hermes 后重跑分类脚本或等 cron。

详情：[`USER_ACTIONS.md` §二](./USER_ACTIONS.md)、[`COMMUNICATION.md`](./COMMUNICATION.md)。

---

## 七点五、AI工作助手（Hermes embed）

看板在 **volc ECS**，Hermes WebUI 在 **bandwagon**；v1.7.101+ 浏览器经 **`/_hermes/`** 同源反代访问 iframe。

### 症状

| 现象 | 常见原因 |
|------|----------|
| **整页黑屏**（不是仅 iframe） | Babel CDN 升级导致 JSX runtime `import` 报错 → 锁定 `@babel/standalone@7.21.5`（v1.7.103+） |
| iframe 空白 / 登录页 | embed 鉴权竞态、Service Worker 缓存旧资源 → Hermes ≥ 0.3.62.31，硬刷新 + 清站点数据 |
| **发消息 403** Cross-origin | iframe POST 的 Origin 为 `your-domain.example.com`，Hermes CSRF 未白名单 → Hermes ≥ 0.3.62.32 + `HERMES_EMBED_ORIGINS` |
| iframe 502 / 连接被拒绝 | nginx 未配置 `/_hermes/` 或 bandwagon Hermes 宕机 |
| embed URL 报错 | 看板 `.env` 缺 `HERMES_PASSWORD` 或 Hermes 会话创建失败 |

### 排查

```bash
curl -sS -b /tmp/ob.cookies "$BASE_URL/api/assistant/embed" | jq .
curl -sS -o /dev/null -w "hermes health: %{http_code}\n" "$BASE_URL/_hermes/health"
```

| 检查项 | 位置 |
|--------|------|
| nginx `/_hermes/` | volc `/etc/nginx/sites-enabled/onboarding` ← `deploy/nginx-onboarding.conf` |
| `HERMES_EMBED_ORIGINS` | bandwagon `/srv/hermes-native/.env` |
| Hermes 版本 | bandwagon `cat /srv/hermes-native/VERSION`（≥ 0.3.62.32） |
| 浏览器控制台 | `Cannot use import statement` → 看板 Babel 版本；`403 Cross-origin` → Hermes CSRF |

模块说明：[`AI_ASSISTANT.md`](./AI_ASSISTANT.md)。

---

## 八、知识库

### 症状

- 搜索无结果 / 只有关键词命中
- 飞书文档未出现在知识库
- 导出到飞书 500

### 排查

| 问题 | 方向 |
|------|------|
| 向量检索弱 | 生产是否安装 embedding：`scripts/install_kb_embedding.sh` 后 restart API |
| 飞书文档未同步 | OAuth 含 drive/docx/wiki scope；`feishu_doc_sync.py` 日志；webhook 见 USER_ACTIONS U23 |
| reconcile 中断 | SSH 断线会导致长跑中断；用 `nohup` 或等 cron 04:00 |
| 导出失败 | 查 API 返回；曾见于 docx `document_id` 字段路径错误（见 CHANGELOG 1.7.x） |

```bash
curl -s "$BASE_URL/api/knowledge/search?q=测试&limit=5" -b /tmp/ob.cookies
curl -s -X POST "$BASE_URL/api/sync/feishu-docs" -b /tmp/ob.cookies
```

模块说明：[`KNOWLEDGE.md`](./KNOWLEDGE.md)。

---

## 九、发布与版本

### 症状

- 侧边栏版本与 [`VERSION`](../VERSION) 不一致
- 代码已 merge 但线上仍是旧 UI
- `browser_smoke` 版本检查 FAIL

### 排查

```bash
cat VERSION
curl -s "$BASE_URL/" | grep -o 'v[0-9.]*' | head -3   # 或看侧边栏
ssh root@YOUR_SERVER_IP 'cd /opt/onboarding-dashboard && git log -1 --oneline && cat VERSION'
```

| 原因 | 处理 |
|------|------|
| 未 deploy | 从**集成分支**执行 `./scripts/deploy_prod.sh`（见 [`DEVELOPMENT.md` §二 ①](./DEVELOPMENT.md#①-读规范)） |
| 只 git pull 未 restart | `systemctl restart onboarding-api` |
| VERSION 与 index.html 未同步 | 发版 checklist：改 `VERSION` + `index.html` title/侧栏（[`DEVELOPMENT.md` §⑤](./DEVELOPMENT.md)） |
| 浏览器缓存 | 硬刷新或无痕窗口 |

---

## 十、前端 UI

### 症状

- 切换菜单黑屏
- **整页黑屏**（v1.7.103 前：Babel automatic JSX runtime）
- **仅资讯 Tab 黑屏**（v1.7.128–129：`published_at` 展示调用未定义的 `formatDate` → v1.7.130 补全局函数）
- 控制台 `ReferenceError` / `formatDate is not defined`（进入 `#intel` 即崩）
- 控制台 `ReferenceError` / React Hooks 顺序错误
- 某 Tab 布局错乱

### 排查

1. 浏览器 DevTools → Console / Network
2. 跑 `./scripts/browser_smoke.sh`（覆盖 B1–B8，见 [`ACCEPTANCE.md` §零](./ACCEPTANCE.md)）
3. 对比 [`CHANGELOG.md`](../CHANGELOG.md) 最近 UI 改动

**常见原因：** `index.html` 单文件 SPA，Hooks 必须在组件顶层、分支间不可调换顺序；发版前 **不要跳过 browser_smoke**（见 DEVELOPMENT §五）。整页黑屏见 **[§7.5 AI工作助手](#七点五ai工作助手hermes-embed)**（Babel 锁定）。资讯 Tab 黑屏：Console 搜 `formatDate is not defined`，确认 `index.html` 有全局 `function formatDate(iso)`（≥ v1.7.130）。

定因后按 **[§一 ④ 跳回开发流程](#四跳回开发流程development-二)** 进入 DEVELOPMENT，不要只在排查文档里改完就算完。

贴纸/图标问题 → [`ICON_LIBRARY.md`](./ICON_LIBRARY.md)。

---

## 十一、本地开发

### 症状

- `pip install` 后仍 ImportError
- 知识库向量相关报错
- 本地无数据

### 排查

```bash
pip install -r requirements.txt
# 可选向量
pip install -r requirements-kb.txt

cp .env.example .env   # 或参照 USER_ACTIONS 手工建 .env
DB_PATH=./data.db python3 -m uvicorn server:app --reload --port 8000
```

| 问题 | 说明 |
|------|------|
| 无飞书数据 | 本地需自有 OAuth token 或连生产只读调试（勿把生产 db 提交进 git） |
| `data.db` 锁 | 勿同时开多个 uvicorn 写同一 `DB_PATH` |
| Playwright smoke 跳过 | 无 `playwright_cli.sh` 时 browser_smoke 会 WARN 退出 0；需手工验收 |

---

## 十二、仍无法解决时

按 **[§一 ①–②](#一排查闭环流程)** 再收一轮信息；仍无结论时：

1. **现象：** 哪个页面 / 哪个 API / 期望 vs 实际  
2. **环境：** 本地 or `your-domain.example.com`；`VERSION`  
3. **脚本输出：** `verify_release.sh`、`browser_smoke.sh` 完整 FAIL 行  
4. **日志：** `journalctl -u onboarding-api` 与 `/var/log/onboarding-feishu-sync.log` 相关段落  
5. **最近变更：** `git log -5`、`CHANGELOG` 对应版本  
6. **已读模块：** 模块 doc + 已怀疑的文件路径  

若涉及字段语义或业务规则，先对照 [`DOMAIN_MODEL.md`](./DOMAIN_MODEL.md)。  
若最终要改代码，必须走 **§一 ③–④**（[定因确认预期](#定因确认修改预期) → [跳回 DEVELOPMENT](./DEVELOPMENT.md#二标准工作流8-步)）。

---

## 变更记录

| 版本 | 说明 |
|------|------|
| 1.1 | §一 排查闭环（索引 → 定模块读代码 → 确认预期 → 跳回 DEVELOPMENT → 验证） |
| 1.0 | 初版：分场景排查 + 诊断命令 + 日志位置 |
