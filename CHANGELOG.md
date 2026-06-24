# Changelog

格式基于 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)。版本号见 [`VERSION`](VERSION)，与页面角标 `v*` 保持一致。

## [Unreleased]

## [1.7.138] - 2026-06-24

### Added
- **Memory Gateway 行为轨迹**：`memory_capture.py` 在目标/待办/沟通/资讯/知识库/飞书同步等关键动作后 fire-and-forget 写入本机 Memory Gateway `POST /capture`（L0 中文叙述体 → L1 episodic）
- **捕获点**：目标 CRUD；待办 CRUD + 飞书任务/日历同步；沟通分类与自动回复；邮件 enrich；资讯已读/同步/沉淀；知识库沉淀；实体关联变更
- **内部 API**：`POST /api/internal/memory/capture`（复用 `X-Onboarding-Intel-Token`）供脚本补录
- **`POST /v1/embeddings`**：OpenAI 兼容 embedding 路由（`embedding_openai_api.py`），供 Memory Gateway hybrid recall 调用本机 BGE
- **资讯源**：小宇宙「五源小酒馆」播客 RSS（`src-xyz-wuyuan`）；关注领域「创业 · 播客」
- **`scripts/simulate_memory_capture.py`**：模拟全部 Memory 埋点并扫描叙述体规则，便于回归自检

### Changed
- **Memory L0 中文叙述体**：优先级/阶段/目标层级/阅读状态等标签中文化；变更描述「由 X 变更为 Y」
- **embedding**：支持 `HF_HUB_OFFLINE=1` 离线加载本机模型；新增 `embed_batch` 批量向量

## [1.7.137] - 2026-06-24

### Changed
- **待办日程侧栏**：无截止日期的未完成待办也会出现在 **「其他」** 分区（排在有未来截止日的待办之后），并标注「无截止日」

## [1.7.136] - 2026-06-23

### Changed
- **headless guard**：intel-sync 约定临时文件 `/tmp/onboarding-intel-{token}.json`，仅允许 `rm -f` 删除该格式单文件（禁止 `*` 通配符）

## [1.7.135] - 2026-06-23

### Changed
- **资讯标题规范**：`{品牌} - {中文总结}`；品牌名保留 OpenAI/MiniMax/Claude 等约定写法，禁止「开放人工智能/迷你麦/克洛德」等翻译
- **入库后处理**：`intel_summarize.normalize_intel_title` 在写库前自动补品牌前缀并修正误译；同步时 `resummarize` 会回刷在库标题
- **Hermes skill**：`onboarding-intel-summarize` v1.2.0、`onboarding-intel-sync` v3.0.7

### Fixed
- **资讯 cron batch 500**：skill 偶发把 `body` 发成 JSON 数组，`intel_validate` 调 `.strip()` 崩溃导致整批写入失败；入库前 `_sanitize_intel_item` 统一转字符串

## [1.7.134] - 2026-06-22

### Fixed
- **Headless guard 在 SSE 读流阻塞时漏批**：Agent 等待 approval/clarify 期间 HTTP SSE 无新 chunk，`_consume_sse_stream` 此前不轮询 pending，导致 cron 出现 120s clarify / 300s approval 超时；读流期间启动后台 drain 线程（0.35s 轮询 `/api/approval/pending` 与 `/api/clarify/pending`）

## [1.7.133] - 2026-06-22

### Fixed
- **AI 大模型周报未入库（skill 路径）**：Hermes cron 日志显示多轮 `onboarding-intel-sync` 仅扫 RSS/官网、从未触达 B 站；`intel-sync` skill v3.0.6 增加 Phase 2 **B 站必扫**步骤（优先于 RSS，引用 `web-content-harvesting`）；清理无对应 `intel_items` 的误写入 `intel_seen_external`（避免 skill 永久跳过）

## [1.7.132] - 2026-06-22

### Fixed
- （已撤回 Path B 方案，见 1.7.133 skill 修复）

## [1.7.131] - 2026-06-22

### Changed
- **资讯沉淀加速（同步，不 defer）**：进程启动后台预热 embedding 模型；相同 `embed_text` 跳过重复向量化；飞书文件夹列表 TTL 缓存（默认 5 min）
- 沉淀/导出仍为阻塞 API：失败立即返回错误，不做后台 fire-and-forget

## [1.7.130] - 2026-06-22

### Fixed
- **资讯页黑屏**：v1.7.128 卡片/详情展示 `published_at` 时调用未定义的 `formatDate()`，React 崩溃；补全全局 `formatDate` 辅助函数

## [1.7.129] - 2026-06-20

### Fixed
- **kb-summarize 审批卡住**：headless guard 允许 Hermes workspace 内 kb 摘要临时 JSON 的 `rm`；skill 禁止写临时文件、须直接输出 JSON

## [1.7.128] - 2026-06-20

### Changed
- **intel-sync skill v3.0.5**：arXiv 标题 `{主题}论文发布`；全条目 summary 带发布日期前缀；跳过复述旧产品的 arXiv 论文
- **intel-summarize v1.1.1** 与 `intel_validate` 对齐发布日期 / arXiv 标题校验
- 资讯卡片与详情展示 `published_at`

## [1.7.127] - 2026-06-19

### Changed
- 同步 Hermes `onboarding-communication-auto-reply` skill v1.0.2：品牌名/通用英文术语保留原文，不强行汉化（如 MiniMax）

## [1.7.126] - 2026-06-19

### Changed
- **Hermes 后台调用统一为 `run_headless_skill`**：沟通分类、邮件 enrich、KB 摘要、intel 同步/Worker 与资讯摘要对齐（调一次 skill、拿结果）
- **`docs/DEVELOPMENT.md` §四** 新增「Hermes 调用原则」：侧栏 iframe 为唯一多轮对话例外；后台禁止自建 SSE / 多轮 session

## [1.7.125] - 2026-06-19

### Changed
- **Headless guard 审批策略改 deny-list**：除删除/破坏性外，所有 approval 类型（execute_code、terminal、network 等）默认 ALLOW session
- 轮询 `/api/approval/pending` 与 `/api/clarify/pending`，补 SSE 漏事件，减少 BLOCKED 超时与侧栏待审批残留

## [1.7.124] - 2026-06-19

### Changed
- **侧栏未读角标对齐**：改用 flex 居中；个位数固定 16px 正圆，两位数/99+ 用更窄胶囊，避免数字偏位或被裁切

## [1.7.123] - 2026-06-19

### Changed
- **侧栏未读角标样式**：弃用 Ant Badge（折叠侧栏易被裁切），改为自定义胶囊角标；两位数未读加宽显示，展开/折叠两种布局分别优化

## [1.7.122] - 2026-06-19

### Fixed
- **侧栏资讯未读不显示**：`/api/intel/stats` 每次请求重复跑全表 backfill 导致 DB 锁、接口 500；改为仅在新增列时 backfill
- 侧栏资讯未读数增加 localStorage 缓存，接口短暂失败时仍显示上次成功值

## [1.7.121] - 2026-06-19

### Added
- **侧栏新消息提醒**：左侧菜单「沟通」「资讯」显示未读数（折叠时图标 Badge）；不在当前模块时可见，进入对应模块后隐藏侧栏角标（模块内仍有子 Tab 提醒）

## [1.7.120] - 2026-06-19

### Fixed
- **资讯缺来源**：v3 batch 未填 `source_name` 时，写库前从 `external_id` / `intel_sources` 自动补全；校验要求 `source_name` 必填
- **摘要质量门槛**：拒摘要过短、无句号收束、与标题雷同或句尾突兀截断

### Added
- `intel_enrich.py`、`scripts/intel_backfill_source_names.py`（修复历史空来源）

## [1.7.119] - 2026-06-18

### Changed
- 文档：headless SSE 多轮 turn 取 session 最终正文；auto-reply dry-run 验收步骤

## [1.7.118] - 2026-06-18

### Fixed
- **Headless Hermes SSE**：多轮 tool turn 不再在首个 `done` 截断；轮询 session 取最终 assistant 正文
- **auto-reply JSON 解析**：支持 markdown 围栏与嵌套 `citations` 对象

## [1.7.117] - 2026-06-18

### Added
- **咨询自动回复管线**：`communication_auto_reply.py` 接入 `run_headless_skill` + 飞书发送 + 待审计落库
- **`/api/internal/agent/*`**：Hermes 跨机知识库/待办/资讯只读 API（`HERMES_AGENT_API_TOKEN`）
- **`scripts/test_auto_reply.py`**：dry-run / live 联调脚本

### Changed
- `hermes_headless_guard`：信任 `agent-api.sh`；新增 `auto-reply` clarify workflow
- 一轮闭合分类后自动尝试 `try_auto_reply_for_round`

## [1.7.116] - 2026-06-18

### Added
- **`hermes_headless_guard`**：看板后台 Agent 公共守护服务（自动审批 + clarify 自动回复）；标准入口 `hermes_client.run_headless_skill()`
- 文档 [`docs/HERMES_HEADLESS_GUARD.md`](docs/HERMES_HEADLESS_GUARD.md)

### Changed
- `hermes_auto_approval.py` 改为薄 re-export；`invoke_skill` 保留为兼容别名
- 内置 workflow clarify 模板：`intel-sync` / `classify` / `summarize` / `default`；支持 `register_workflow_clarify` 扩展

## [1.7.115] - 2026-06-18

### Changed
- Hermes clarify 自动回复改为工作流导向（按目标交付结果），不再使用「继续执行」式话术

## [1.7.114] - 2026-06-18

### Fixed
- **Hermes 自动审批**：trusted onboarding 脚本（intel-api.sh）、workspace 临时 `rm` 不再误 DENY；`invoke_skill` 默认 SSE + auto_approve

## [1.7.113] - 2026-06-18

### Changed
- v3 batch 写库默认 **不再** 逐条 invoke `onboarding-intel-summarize`；中文成稿仅由 intel-sync skill 负责；`INTEL_RESUMMARIZE_ON_SYNC` 默认关

## [1.7.112] - 2026-06-18

### Fixed
- **invoke_skill 只发 slash 引用**（`/onboarding-<skill> …`），不再把 SKILL.md 全文嵌入 prompt；v3 cron 指令简化为 `cron`

## [1.7.111] - 2026-06-18

### Fixed
- intel-sync v3：解析 Hermes ```json 围栏摘要；摘要丢失时若 batch 已写入则仍报 ok

## [1.7.110] - 2026-06-18

### Added
- **资讯领域维护体系**：`intel_focus_areas.py` 登记源↔领域；`docs/INTEL_SOURCES_REGISTRY.md` + `scripts/intel_sources_registry.py` 可检索；`GET /api/internal/intel/focus-areas`

## [1.7.109] - 2026-06-18

### Changed
- **资讯源改为一等定向源**：语音/外呼/CPaaS 从泛搜 web_search 改为 official_site（ElevenLabs、CosyVoice、豆包语音、一知/百应、Bland/Retell/Vapi、Twilio 等）；旧 6 条泛搜源标记 deprecated
- `user_focus` 精简为与 catalog 实体对齐，仅辅助策展

## [1.7.108] - 2026-06-18

### Changed
- **资讯关注领域**扩展：海外 AI 外呼/语音线路/短信、TTS/ASR/端到端语音、一知/百应、印尼/墨西哥落地、企朋生态；`intel_user_focus.py` + `INTEL_USER_FOCUS` 可覆盖
- 新增 work tier **web_search 源** 6 条（语音栈、国内外 AI 外呼、海外通讯、印尼/墨西哥）

## [1.7.107] - 2026-06-18

### Changed
- **资讯 v3**：cron 仅 invoke `onboarding-intel-sync`；skill 经 `intel-api.sh` 调 `/api/internal/intel/*` 完成 seed/扫源/写库
- **internal API**：context、purge、sources CRUD、items/batch（`INTEL_API_TOKEN`）
- **Skill 3.0**：skill-arbiter 渐进披露；description 标明 Cron 专用、禁止自动路由
- legacy v2.1：`INTEL_SYNC_LEGACY=1`

## [1.7.106] - 2026-06-18

### Changed
- **资讯 cron**：**09:30、15:00、19:00** 三次；显式 `INTEL_PYTHON_DETECT=0`、`INTEL_AGENT_SEARCH=0`、`HERMES_AUTO_APPROVE=1`、`INTEL_HERMES_TIMEOUT=900`
- **资讯 pipeline v2.1**：Skill 全权扫源/策展/中文；Python 仅 purge + 校验写库
- **写库前校验** `intel_validate.py`；校验失败 **最多再跑 1 次 skill**（`INTEL_SKILL_MAX_ATTEMPTS=2`）
- **Hermes 后台自动审批** `hermes_auto_approval.py`（破坏性操作拒绝）
- **intel-sync 超时** 默认 15min（可设 20min）
- **Hermes 会话**：后台 job 标题 `onboarding:<skill>@UTC`；WebUI 侧栏默认隐藏（Hermes ≥ 0.3.62.35）
- **对比脚本** `scripts/intel_sync_compare.py`；历史会话整理 `scripts/tag_onboarding_hermes_sessions.py`

## [1.7.105] - 2026-06-17

### Changed
- **AI 助手预加载**：登录后主界面渲染完成后后台加载 Hermes iframe；展开/收起仅控制显示，不再每次点开重新加载

## [1.7.104] - 2026-06-17

### Fixed
- **AI 助手发消息 403**：Hermes 侧 `HERMES_EMBED_ORIGINS` 纳入 CSRF 白名单（iframe 经 `/_hermes/` 反代时 Origin 为看板域名）

### Changed
- **助手侧栏默认宽度** 400px（原 520px / 44vw），左缘可拖动调整（300–560px，写入 localStorage）
- **待办标已完成**：不再删除飞书日历日程（仅 **已放弃** 或 **删除待办** 时删日程）；与 [`FEATURES.md`](docs/FEATURES.md) / [`DOMAIN_MODEL.md`](docs/DOMAIN_MODEL.md) 对齐

### Docs
- [`docs/AI_ASSISTANT.md`](docs/AI_ASSISTANT.md)、[`docs/FEATURES.md`](docs/FEATURES.md)、[`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) 更新至 v1.7.104

## [1.7.103] - 2026-06-17

### Fixed
- **整页黑屏**：锁定 `@babel/standalone@7.21.5`；新版 Babel 默认 automatic JSX runtime 会注入 `import from "react/jsx-runtime"`，在浏览器内联脚本中无法执行，React 无法挂载

## [1.7.102] - 2026-06-17

### Added
- **各页筛选状态持久化**：目标/待办/沟通/资讯/知识库的筛选项写入 `sessionStorage`；切换侧边栏 Tab 与普通刷新（F5）保留；强制刷新（Ctrl/Cmd+Shift+R）或异常 reload 时清空

## [1.7.101] - 2026-06-17

### Fixed
- **AI工作助手 iframe 加载失败**：embed URL 改走同源 `/_hermes/` nginx 反代（不再让浏览器直连 `hermes.your-domain.example.com`）；加载失败时显示重试按钮
- **助手侧栏图标**：标题与入口改用贴纸库 `section.ai`（帕姆）、Hermes 状态用 `section.intel`（银狼），与左侧导航一致

### Added
- **`deploy/nginx-onboarding.conf`**：`/_hermes/` → bandwagon Hermes 反代配置
- **`HERMES_EMBED_PUBLIC_BASE`** / **`ONBOARDING_PUBLIC_URL`** 环境变量（可选）

## [1.7.100] - 2026-06-17

### Changed
- **Path A 瀑布全在 skill 内**：Worker v1.2.0 顺序执行 web_search → web_extract → browser；Python 仅传 `fetch_policy`（含 `browser_cdp_url`）
- Hermes 生产：`patch-browser-cdp.py` 启用远程 kr-browser CDP、从 `disabled_toolsets` 移除 browser

## [1.7.99] - 2026-06-17

### Changed
- **Path A 三级兜底**：`web_search` → `web_extract` → `browser`；Worker skill 与 `fetch_urls` 传递；单源超时默认 300s

## [1.7.98] - 2026-06-17

### Changed
- **资讯纳入标准统一**：工作/公司/生活共用 `INTEL_RETENTION_DAYS`（默认 7 天）+ `intel_seen_external` 永久去重（purge/KB 后不再重复入库）
- B站/RSS/Agent 去重键对齐 `known_intel_external_ids`；skill 文档默认窗口改为 7 天

## [1.7.97] - 2026-06-16

### Changed
- **AI工作助手改为 Hermes WebUI 嵌入**：侧栏 iframe 加载完整银狼 WebUI；`GET /api/assistant/embed` 签发签名 URL
- 侧栏加宽 ~520px；连点标题 5 次仍重置 Hermes 会话

### Note
- 需 Hermes **≥ 0.3.62.23**（embed iframe）；两端 embed 签名密钥须一致

## [1.7.97] - 2026-06-16

### Changed
- **AI工作助手改为 Hermes WebUI 嵌入**：侧栏 iframe；`GET /api/assistant/embed`
- 侧栏加宽 ~520px

## [1.7.96] - 2026-06-16

### Added
- **AI工作助手增强**：透传 Hermes SSE `thinking` / `reasoning` / `tool` / `tool_complete` / `warning` / `clarify`，侧栏展示思考与工具调用过程
- **斜杠 skill 命令**：解析 `/onboarding-*` 并展开为原生 skill 注入；`GET /api/assistant/skills` + 输入框 `/` 补全

### Changed
- 关键词路由仍走 `onboarding-board-assistant`；显式斜杠不再被错误合并到 board skill
- 用户气泡可显示实际执行的 slash 命令（`meta.display`）

## [1.7.96] - 2026-06-16

### Added
- **公司资讯 — 海外业务源** `src-qipeng-overseas`：印尼/东南亚/中东/非洲出海动态；YCloud `/id/` 本地化、云片国际短信、SIMBOSS 国际物联卡

## [1.7.95] - 2026-06-16

### Added
- **公司资讯源 — 企朋/YCloud 生态**：`RECOMMENDED_COMPANY_SOURCES` 含 YCloud、浙江企朋、云片、SIMBOSS 及第三方行业报道；Path A Agent 补扫扩展至 `tier=company`

## [1.7.94] - 2026-06-16

### Changed
- **AI工作助手 UI**：统一金色星芒 SVG 入口图标（侧栏头、移动端顶栏、右侧展开标签）；收起按钮改为 36×36 面板图标，hover/点击反馈更清晰；右侧「助手」展开条样式与可点区域优化

## [1.7.93] - 2026-06-16

### Changed
- **资讯多规则生命周期**：`listed_at` 入库计时；已读 T+1 默认隐藏 +「已读归档」按钮（T+1～T+7）；T+7 purge；沉淀知识库后立即从资讯删除
- 默认 `INTEL_RETENTION_DAYS=7`、`INTEL_READ_HIDE_DAYS=1`

## [1.7.92] - 2026-06-16

### Fixed
- **资讯页黑屏**：详情 Modal 的 `footer` 在 `detail=null` 时仍读取 `detail.id`，进入 `#intel` 即 React 崩溃；改为 `detail && kbLinkedMap[detail.id]`

## [1.7.91] - 2026-06-16

### Fixed
- **IMAP IDLE 假失败**：正常超时后 `DONE` 收尾不再触发 `cannot read from timed out object`；缩短保活周期至 14 分钟主动重连
- **QQ SSL EOF**：IDLE 读循环捕获断开；手动同步 Gmail 超时（中继开启后仅同步 QQ）

### Changed
- 手动同步 UI：部分失败时 warning + Gmail 中继说明

## [1.7.90] - 2026-06-16

### Fixed
- **侧栏刷新丢对话**：`assistant_messages` 表 + `GET /api/assistant/history`，刷新后恢复聊天记录；Hermes session 仍持久用于 Agent 上下文
- **`hermes_client._hermes_headers`** 误删修复

### Changed
- **资讯「沉淀到知识库」**：打开即选飞书云文档文件夹（与知识库编辑「同步到飞书」一致）；提交 `loading`、成功 toast 后自动关弹窗
- **`docs/DEVELOPMENT.md` §③**：Ant Design / React / 图标库官方链接与异步交互约定
- 后台 `invoke_skill` 会话标题改为 `onboarding:*`，任务结束仍 delete

## [1.7.89] - 2026-06-16

### Added
- **`alert_service.py`**：通用飞书告警 + 退避重试（1→2→4→8→15 分钟）；第 3 次连续失败触发告警
- **事件驱动邮件**：IMAP IDLE 解析 `EXISTS` → 只拉新序号；`email_watch_runner.py`
- **`gmail_push.py`** + `gmail_push_worker.py`：Gmail Pub/Sub 增量（可选，需 OAuth）

### Changed
- 邮件 cron 改为每天 **04:00** 日级补漏；主路径 IDLE / Pub/Sub 事件
- IDLE 断线自动重连 + 飞书告警（`feishu_notify.send_app_alert`）

## [1.7.88] - 2026-06-16

### Added
- **`feishu_notify.py`**：Hermes 审批被拒 / BLOCKED 时向 `FEISHU_TARGET_OPEN_ID` 发飞书提醒
- **侧栏审批条**：SSE `approval` 事件 → 允许/拒绝按钮（`/api/assistant/approval/respond`）

### Changed
- **`onboarding-board-assistant`**：API 调用改走 Hermes 白名单脚本 `board-api.sh`（不再裸 `curl`）
- 后台 `invoke_skill` 检测到 BLOCKED 时飞书告警

## [1.7.87] - 2026-06-16

### Changed
- **看板 Hermes skill 统一加 `onboarding-` 前缀**（Hermes 列表可识别来源）：如 `onboarding-board-assistant`、`onboarding-intel-sync` 等；`invoke_skill()` 与 SKILL frontmatter `name` 已对齐

## [1.7.87] - 2026-06-16

### Added
- **Gmail 美国中继**：bandwagon 拉 IMAP → `POST /api/internal/email-relay` 写入国内看板；`scripts/deploy_email_relay_bandwagon.sh`
- 国内开启 `EMAIL_GMAIL_RELAY_ENABLED=1` 后，本地同步仅保留 QQ

## [1.7.86] - 2026-06-16

### Added
- **`hermes_client.py`**：Hermes 统一客户端；原生 skill 注入（对齐 CLI `/skill-name`）
- **`assistant_service.py`** + `/api/assistant/chat`（SSE）+ `/api/assistant/reset`：AI工作助手接 Hermes
- Skills：`board-assistant`、`kb-summarize`、`intel-summarize`

### Changed
- 沟通 / 邮件 / 资讯 / KB 摘要 / intel Agent 改走 `invoke_skill()`，不再裸拼 SKILL 全文
- 侧栏 Chat 移除 Demo 与浏览器 OpenAI 配置
- 文档：[`AI_ASSISTANT.md`](docs/AI_ASSISTANT.md)、[`FEATURES.md`](docs/FEATURES.md)、[`USER_ACTIONS.md`](docs/USER_ACTIONS.md)

### Fixed
- **邮件 cron 语法错误**：`deploy/onboarding-email-sync.cron` 多一个 `*` 导致自 6/14 22:45 起定时补漏失效；改为 `0 9-21/2 * * *`
- **IMAP IDLE 断线无补拉**：连接异常时触发一次增量 sync 作为兜底

## [1.7.85] - 2026-06-16

### Fixed
- **邮件/飞书同步按钮报错**：`pollBackgroundSync` 写在 IIFE `return` 之后从未执行，前端轮询 `/api/sync/status` 失败；已前移注册逻辑
- **邮件同步 SQLite 锁**：QQ + Gmail 并行写库时偶发 `database is locked`；邮件 DB 连接增加 `busy_timeout=30s`

## [1.7.83] - 2026-06-15

### Added
- [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md)：开发规范与 8 步工作流（概念 → 代码 → 文档 → 发布 → 验收）

### Changed
- [`README.md`](README.md)：重构为入口文档（快速开始、文档地图、架构概览）；功能/API 细节下沉至 FEATURES / DEVELOPMENT
- [`docs/FEATURES.md`](docs/FEATURES.md)、[`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md)：链到 DEVELOPMENT.md
- [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) §二 ①：Git 分支规范并入「读规范」；§一 文档维护原则
- [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) §一：排查闭环（定模块读代码 → 确认预期 → 跳回 DEVELOPMENT）

## [1.7.80] - 2026-06-13

### Changed
- 侧栏 Chat 统一命名为 **AI工作助手**（原「AI 入职助手」）；欢迎语与 system prompt 同步
- 文档：`FEATURES.md`、`AI_ASSISTANT.md`、`DOMAIN_MODEL.md`、`ICON_LIBRARY.md` 更新

## [1.7.79] - 2026-06-13

### Changed
- 知识库工具栏右上角不再显示「本机向量 / API 向量 / 关键词」

## [1.7.78] - 2026-06-13

### Fixed
- 待办页右侧「日程」面板标题补上贴纸图标与数量，移除 ◷ 字符占位

## [1.7.77] - 2026-06-13

### Changed
- 侧边栏菜单加大加疏：栏宽 248px、项高 56px、项间距 14px、贴纸 40px、字号 15px

## [1.7.76] - 2026-06-13

### Changed
- 全站分类区块统一为知识库风格：`TierBlock` + 彩色 18px 分层标题 + 图标 + 数量
- 目标 / 待办 / 资讯 / 沟通 / 知识库共用 `intel-tier-block` 布局；待办取消折叠面板改为平铺分层
- 沟通 Tab 改为知识库式彩色下划线 Tab；卡片网格统一 300px 最小列宽

## [1.7.75] - 2026-06-13

### Changed
- 贴纸图标整体放大：侧边栏 32px、顶栏 30px、层级标题 28px、分类 Chip 18–20px
- 所有分类位补图标：状态/优先级/领域 Chip、沟通 Tab 与目的、资讯/知识库层级、目标统计、空状态
- 目标卡片网格最小宽度 260px，分组标题字号 16px

### Added
- 图标库扩展：`status.pending`、`priority.*`、`domain.*`、`intel.tier.*`、`kb.*`、`comm.tab.*`、`comm.purpose.*`
- `CategoryChip` / `TierTitleRow` / `StickerEmpty` 组件与 `ICON_SZ` 尺寸常量

## [1.7.74] - 2026-06-15

### Added
- 崩铁 Wiki 贴纸混搭图标库：`static/icon-library/`（manifest + 17 张 PNG + `icon-library.js`）
- 侧边栏、顶栏、登录页、AI 助手、目标层级等 UI 统一改用 `<Sticker>` 组件

### Changed
- FastAPI 挂载 `/static` 以提供图标资源

## [1.7.73] - 2026-06-15

### Fixed
- 知识库 → 飞书导出 500：创建 docx 响应为 `data.document.document_id`，原先字段路径错误导致误判失败

## [1.7.71] - 2026-06-15

### Fixed
- 知识库双击卡片黑屏：`KnowledgeEditModal` 在 `return null` 之后调用 Hooks，违反 React 规则导致整页崩溃

## [1.7.70] - 2026-06-15

### Changed
- **移除 ◉ 产出模块**：交付物统一在知识库管理（`source_type=output`）；`#output` 自动跳转 `#knowledge`
- 知识库：分类筛增加「产出」；添加默认来源为产出，可关联目标/待办

## [1.7.69] - 2026-06-15

### Added
- 知识库默认「三类分组」与分页兼容：`grouped=1` 时每类独立取一屏行数（`per_category`），不再把全局 10 条拆成空段
- 分组标题 18px + 颜色区隔（外部/飞书文档/知识库）；每类「查看更多」进入该类分页列表

## [1.7.68] - 2026-06-15

### Added
- 知识库列表分页：`GET /api/knowledge?page=&page_size=`（10/30/50），首屏只拉一页，翻页/改每页条数再加载
- 搜索同样支持 `page` / `page_size`；复合索引 `idx_kb_source_created` 加速筛选排序
- 前端：Pagination 组件；14 寸全屏按卡片网格估算默认每页条数（约 10 条），偏好存 localStorage

## [1.7.67] - 2026-06-15

### Fixed
- 飞书同步：**增量也扫云空间 + 多关键词搜索**，覆盖「与我共享」等有权限云文档（不再仅 wiki）
- 搜索 API 修正：必须传 `search_key`（原先空串无效）
- 云文档统一 `external_id=feishu:drive:{token}`，合并 event/search 重复条目
- OAuth 增加 `search:docs:read`

## [1.7.66] - 2026-06-15

### Fixed
- 知识库列表加载慢：`/api/knowledge/stats` 不再为显示模式标签加载本机 embedding 模型（原先 ~47s）
- 列表查询排除 `embedding` BLOB；目标/待办改为后台加载，不阻塞卡片展示

## [1.7.65] - 2026-06-15

### Added
- 文档：[`docs/FEATURES.md`](docs/FEATURES.md) 总功能清单与路线图
- [`docs/KNOWLEDGE.md`](docs/KNOWLEDGE.md) 重写（飞书同步、编辑规则、webhook、API）
- [`docs/OUTPUT.md`](docs/OUTPUT.md) 产出模块计划（下一迭代）
- [`docs/AI_ASSISTANT.md`](docs/AI_ASSISTANT.md) AI 助手功能列表（再下一迭代）
- README / ACCEPTANCE / USER_ACTIONS / DOMAIN_MODEL 同步至 v1.7.64+ 能力

## [1.7.64] - 2026-06-15

### Added
- 飞书 `drive.file.edit_v1` 等 webhook → 单文档 debounce 同步（高效路径）
- 增量 cron 不再 BFS 全云空间（依赖 webhook + 每日全量）

### Fixed
- 知识库 enrich 时 tags 已为 list 的 TypeError

## [1.7.63] - 2026-06-15

### Added
- **飞书云文档 ↔ 知识库**：自动拉取我的云空间、有权限云文档与知识库（wiki）；定时 cron 增量 + 每日全量
- 飞书文档无天然标签/摘要 → 沿用 Hermes/规则自动生成并向量索引
- **反向同步**：非飞书来源条目可「同步到飞书云文档」，选文件夹写入；来自飞书或已导出条目不可重复同步
- API：`POST /api/sync/feishu-docs`、`GET /api/feishu/docs/folders`、`POST /api/knowledge/{id}/export-feishu`
- OAuth 新增 drive/docx/wiki 读写 scope（需重新授权）

## [1.7.62] - 2026-06-15

### Added
- 知识库：**双击卡片**打开编辑弹窗；客观属性（来源同步的标题/链接/类型等）只读，主观属性（描述、标签、目标/待办关联）可编辑；`manual` 来源额外可改标题与链接
- 后端 `PATCH /api/knowledge/{id}` 按 `source_type` 校验可写字段，响应含 `editable_fields`

## [1.7.61] - 2026-06-15

### Fixed
- 知识库搜索：**混合检索**（向量 + 关键词），英文实体词如「Fable」优先命中正文包含该词的文档，过滤 ~0.33 弱相关噪声

## [1.7.60] - 2026-06-15

### Changed
- **知识库**：移除 `read_status`；卡片展示文档类型（视频/图像/文档等）
- 关联目标/待办以标签展示；本机向量检索（`BAAI/bge-small-zh-v1.5`）

## [1.7.59] - 2026-06-15

### Fixed
- 知识库卡片改用深色主题（与资讯一致）

## [1.7.58] - 2026-06-15

### Added
- **知识库 RAG（Phase 1）**：`kb_items` 表 + CRUD + `/api/knowledge/search` 向量/关键词统一检索
- `embedding_client.py`、`knowledge_summarize.py`、`knowledge_client.py`
- 知识库 UI：卡片（标题链出、标签、描述、创建时间）+ 搜索 + 手动添加
- 资讯 **「沉淀到知识库」** → `POST /api/intel/{id}/promote-knowledge`
- 文档 [`docs/KNOWLEDGE.md`](docs/KNOWLEDGE.md)

### Note
- Agent / 统一 AI 助手召回：**下一阶段**（搜索 API 已预留）

## [1.7.57] - 2026-06-14

### Added
- **飞书日历事件订阅**：处理 `calendar.calendar.event.changed_v4` / `calendar.calendar.changed_v4` Webhook
- `scripts/feishu_calendar_subscribe.py` — API 层订阅个人主日历日程变更
- `scripts/set_feishu_webhook_env.py` — 写入 Webhook 加密密钥到 `.env`
- 日历 reconcile：`prune_orphan_feishu_calendar_todos`；删除事件时清理 feishu 来源待办

### Changed
- **日历 cron** 改为每 **2 小时** `--reconcile`（任务仍 5 分钟）
- Webhook **加密**为推荐配置；`FEISHU_VERIFICATION_TOKEN` + `FEISHU_ENCRYPT_KEY` 必填（平台开启加密时）

## [1.7.56] - 2026-06-14

### Added
- **飞书事件订阅 Webhook** `POST /api/webhooks/feishu/events` — `im.message.receive_v1` 主动入库 + 单会话补拉
- **邮件 IMAP IDLE** 常驻进程 `scripts/email_idle_worker.py` + `deploy/onboarding-email-idle.service`
- `sync_state` 表记录上次 reconcile 时间；`feishu_im_sync.py --reconcile`

### Changed
- **cron 策略**：IM / 邮件改为 **每 2 小时补漏**；日历/任务仍 5 分钟
- 飞书 IM cron 使用 `--reconcile`（7 天窗口）；日常依赖 Webhook 增量

## [1.7.55] - 2026-06-14

### Changed
- **飞书 IM / 邮件同步解耦**：后台独立线程 + `GET /api/sync/status`；两个按钮互不阻塞，可并行跑
- **飞书 IM 性能**：并行拉会话消息；无新消息跳过 backfill/recompute；仅修复 `ou_`/`cli_` 显示名；默认拉取 3 天；每会话 batch commit
- **飞书分类**：规则优先，仅「非 @ 的普通群消息需 high 关联」时才调 Hermes
- **邮件性能**：IMAP header peek 预筛 + DB 去重后再拉正文；QQ/Gmail 并行同步；15s 超时；同步路径规则分类，Hermes 留给 backfill

## [1.7.54] - 2026-06-14

### Added
- `scripts/feishu_migrate_agent_events_to_personal.py` — 看板待办日程从东马/冬马 Agent 日历迁到**个人主日历**（删 Agent 副本、补个人副本）
- purge `--apply` 时：Agent 日历上仍有看板对应日程 → 自动触发上述迁移（不再「保留在冬马」）

### Fixed
- **Agent 日历删日程**：应用创建的冬马/东马日程用 **tenant_access_token** 删除（用户 OAuth 在 Agent 日历多为 reader，会 403）
- **`sync_todo_calendar`**：待办仍挂在 Agent 日历时，同步时从 Agent 删掉并在个人日历 PATCH/创建（避免重复 POST）
- **`feishu_sync_exclusions` INSERT** 已在 1.7.53 修复；本版补齐迁移与文档

## [1.7.53] - 2026-06-14

### Added
- `scripts/feishu_purge_orphan_events.py` — 清理看板已删、飞书仍留的日程（默认扫东马/Agent 日历）

### Fixed
- 删除待办时恢复飞书日程同步删除 + exclusion 写入
- Agent 日历删除首版：引入 `delete_calendar_event_for_todo` + tenant token

## [1.7.52] - 2026-06-14

### Fixed
- **飞书 OAuth 频繁失效**：refresh 成功后同步写入 `.env`（飞书 refresh_token **单次轮换**）；文件锁 + 原子写入；API 401 自动刷新 access_token；invalid_grant 明确提示重授权

## [1.7.51] - 2026-06-14

### Fixed
- 飞书日历：已结束日程写入 `feishu_sync_exclusions`，且不再回写已有待办的 title/ddl（防止 cron 刷新过期日程）
- 部署脚本：`P data.db` 保护 + 部署前后校验 DB 大小/时间戳，若被覆盖则中止

## [1.7.50] - 2026-06-14

### Fixed
- **群消息可见性**：免打扰群仅 @我/@全体/引用我进看板；普通群第三条改为大模型 **high** 强关联才进看板
- **飞书免打扰同步**：IM 同步拉取 App 免打扰状态（`feishu_muted`），与看板手动屏蔽合并生效
- **数据不被部署覆盖**：`seed_data()` 改为 `ONBOARDING_SEED_DATA=1` 才写入演示数据
- **已完成待办不被飞书拉回 pending**；删除的日历/任务待办写入 `feishu_sync_exclusions`，同步不再重建
- **删除/完成待办**：按 `feishu_calendar_id` 同步删除飞书日程（个人主日历或历史冬马/Agent 日历）；**新建**日程仅写入个人主日历

### Added
- `scripts/deploy_prod.sh` — rsync 部署时排除 `data.db`、`.env`、`.feishu_token.json`
- `docs/COMMUNICATION.md` — 群消息进看板规则说明

## [1.7.49] - 2026-06-14

### Fixed
- RSS/官网英文摘要不再直接展示：`is_mostly_english` 检测 → 强制 Hermes **中文翻译摘要**（含 title）
- 同步时自动修复库内已有英文条目（`resummarize_non_chinese_items`）

## [1.7.48] - 2026-06-14

### Added
- **Path A 并行补扫**：`intel_agent_search.py` — 每源独立 Hermes Worker，默认 4 路并行
- Skill 拆分：`intel-official-search`（编排）+ `search-one-source`（单源 Worker）

### Changed
- 官网补扫从「一次串行 Agent 扫 6 源」改为「6 Worker 并行，墙钟 ≈ 最慢单源」
- 环境变量：`INTEL_AGENT_PARALLEL=4`、`INTEL_AGENT_SOURCE_TIMEOUT=180`

## [1.7.47] - 2026-06-14

### Added
- **Path B — RSS fetcher**（`intel_feeds.py`）：OpenAI / Google / DeepMind / Hugging Face / arXiv 等
- **Path A — Agent 官网补扫**（`skills/intel-official-search/`）：Anthropic / Mistral / Meta / xAI / DeepSeek 等无 RSS 源
- `scripts/intel_trial_sync.py` — 分路径试跑（`--mode feeds|agent-search|full`）

### Changed
- 同步管道：B站 + RSS 合并候选 → Agent 策展 → Agent 补扫无 RSS 源
- Hermes 流式超时默认 480s（`INTEL_HERMES_TIMEOUT`）

## [1.7.46] - 2026-06-14

### Added
- **资讯 AI 摘要**：`intel_summarize.py` — Hermes/规则将 B 站链接清单转为可读 summary + bullet body
- **3 天保留策略**：`intel_retention.py` — 仅展示/拉取近 N 日；超期自动 purge（`INTEL_RETENTION_DAYS=3`）
- 同步时 **resummarize** 修复库内仍为链接堆砌的旧条目

### Changed
- 资讯卡片展示摘要而非原始链接；详情弹窗显示 bullet 正文
- B 站 collect 仅近 3 天新期；Agent 不可用仍入库但必经摘要
- 资讯页提示「仅展示近 3 天」

## [1.7.45] - 2026-06-14

### Added
- **推荐信息源 catalog**（152 期周报统计）：OpenAI/Anthropic/Google 等 17 个 `intel_sources`
- **Hermes Agent 资讯策展**：`skills/intel-sync/SKILL.md` + `intel_hermes.py`
- `scripts/intel_agent_sync.py` — cron 激活 Agent（collect → 过滤 → 入库）
- `scripts/intel_collect_raw.py` — 预收集 B 站新期候选

### Changed
- 默认 `INTEL_SYNC_MODE=agent`；`script` 模式为不经 Agent 的直写回退
- cron 改为跑 `intel_agent_sync.py` 而非裸脚本拉取

## [1.7.44] - 2026-06-14

### Changed
- B 站资讯同步改用 Hermes **`bilibili-video-extract`** 同款 `ugc_season` 合集 API（避免 UP 空间 风控）
- 增量：仅拉取未入库的新期周报；`intel_sync.py` 增加 SQLite busy_timeout

## [1.7.43] - 2026-06-14

### Added
- **B 站资讯源**：`intel_bilibili.py` 拉取 UP 主新视频；内置 **AI 大模型周报 · Akinokoe**（`mid=103118875`）
- 标题关键词过滤（大模型周报 / 产业周报等）；同步写入「工作·行业」并默认 **重点关注**
- 每日 cron 模板 [`deploy/onboarding-intel-sync.cron`](deploy/onboarding-intel-sync.cron)（08:00）

## [1.7.42] - 2026-06-14

### Added
- **沟通 → 公司资讯（手动）**：`POST /api/communications/{id}/promote-intel`；卡片菜单与编辑弹窗「加入公司资讯」
- 已晋升的沟通显示「公司资讯」标签；按 `communication_id` 去重

## [1.7.41] - 2026-06-14

### Added
- **⬡ 资讯**模块（原「信息」）：`intel_items` 表、API、三栏 UI（工作·行业 / 公司 / 生活）
- 已读/未读、重点关注、详情弹窗；[`docs/INTEL.md`](docs/INTEL.md) 产品规格与分阶段路线

### Changed
- 侧栏与路由 `#intel`（兼容 `#info`）

## [1.7.40] - 2026-06-14

### Fixed
- `browser_smoke.sh`：版本号读 `VERSION` 文件；沟通 Tab 空数据仍验收布局
- 沟通点对点/群聊 Tab 无消息时展示分栏空态，不再整页 `Empty`

### Changed
- 文档同步至 v1.7.39 功能状态（正式数据、双邮箱、OAuth、名称解析）

## [1.7.39] - 2026-06-14

### Fixed
- 飞书沟通卡片：群成员/公众号名不再显示 `ou_`/`cli_` id（IM 群成员 API + 会话名解析）

## [1.7.38] - 2026-06-14

### Fixed
- 飞书 OAuth：缓存 access_token，文件锁避免 cron 连刷 3 次 refresh 导致 token 作废

## [1.7.37] - 2026-06-14

### Fixed
- 飞书日历同步 `todos.id UNIQUE`：事件/任务 todo id 改用 SHA256，并兼容旧截断 id 做 upsert

### Changed
- 正式启用：清理沟通 demo 数据，`ONBOARDING_DEMO_DATA=0` 停止重启灌入

## [1.7.36] - 2026-06-14

### Added
- 多邮箱 IMAP：QQ（`EMAIL_*`）+ Gmail（`EMAIL_GMAIL_*`）可同时同步

## [1.7.35] - 2026-06-14

### Changed
- 沟通「未回复/已回复」改为只读客观状态，看板不可手动切换

## [1.7.34] - 2026-06-14

### Changed
- 飞书日历：仅拉取/写入个人主日历（用户）；删除待办不触碰 Agent 日历（冬马-hermas）

## [1.7.33] - 2026-06-14

### Added
- 邮件已读/未读 PATCH 同步至 IMAP（`read_sync_status` / ✓⚠ 标识）
- 飞书消息已读不可在看板修改（无客户端同步 API）

## [1.7.32] - 2026-06-14

### Fixed
- 飞书日历同步：跳过已结束日程，拉取窗口从今日 0 点起（不再导入过去 7 天过期事件）

## [1.7.31] - 2026-06-14

### Added
- 邮件 Agent/规则摘要（`ai_summary`）+ 目的分类（通知/询问/营销/任务/其他）
- 邮箱来源标识（QQ/Gmail/飞书 + 地址）、双击跳转对应邮件
- 标签行简略展示（过长省略，悬停看全文；超出数量显示 +N）

## [1.7.30] - 2026-06-14

### Added
- `scripts/email_sync.py` + `deploy/onboarding-email-sync.cron`：邮件 **09:00–21:00 每 30 分钟**自动同步

## [1.7.29] - 2026-06-14

### Added
- `todo_demo_data.py` + `scripts/purge_demo_todos.py` — 清理 onboarding seed 与飞书同步 smoke 测试待办

### Fixed
- QQ/Gmail IMAP 同步：修复检查「已回复」后未回到 INBOX 导致后续邮件全部跳过
- 邮件收件人匹配支持 QQ + Foxmail 别名；按 Date 二次过滤近 N 天

## [1.7.28] - 2026-06-14

### Fixed
- 编辑待办：状态 / 优先级 / 分类恢复 `ChipPicker` 气泡点选（误还原为下拉框）

## [1.7.27] - 2026-06-14

### Changed
- 沟通卡片标题行与正文之间增加分隔线（`.comm-card-head` 底边），邮件 Tab 标题/正文区隔更清晰

## [1.7.26] - 2026-06-14

### Changed
- 沟通分栏标题加粗、分色（未读=红 / 已读未回=黄 / 已回复=绿 等），左侧色条区分，不再与卡片金色混淆
- 审计区恢复 **左右两栏**（待审计 | 已审计），可拖至右侧
- 浏览器冒烟脚本：弹窗关闭后再导航；版本检查改用 `document.title`

## [1.7.25] - 2026-06-14

### Changed
- 沟通分类标签分色加强、字号略大（`.comm-purpose-chip`）
- 审计区改为纵向全宽卡片网格，与上方卡片对齐；拖放高亮不再挤偏布局
- 文档全量同步至 v1.7.25（README / ACCEPTANCE / COMMUNICATION / DOMAIN_MODEL / USER_ACTIONS）

## [1.7.24] - 2026-06-14

### Changed
- 沟通卡片改为四行：标题 · 正文 · 回复行 · 标签行（回复与正文分行展示）

## [1.7.23] - 2026-06-14

### Changed
- 沟通分栏改为三档：未读·未回复 / 已读·未回复 / 已回复（取消「未读·已回复」）
- 业务规则：手动已回复 ⇒ 必已读；仅自动回复可未读+已回复
- demo 数据按规则修正；启动时 repair 历史脏数据

## [1.7.22] - 2026-06-14

### Fixed
- 沟通卡片：移除 Ant Design Card 自带 `title` 头，**人/群/邮箱 · 时间** 作为第一行大字标题

## [1.7.21] - 2026-06-14

### Added
- 结构化沟通测试数据 22 条（重点/点对点/群聊/通知/邮件 × 已读回复四象限 + 审计）
- `scripts/purge_demo_communications.py` — 正式启用前一键清理 demo
- `scripts/reseed_demo_communications.py` — 开发环境刷新 demo
- 环境变量 `ONBOARDING_DEMO_DATA`（默认 `1`；设为 `0` 停止启动时灌 demo）

## [1.7.20] - 2026-06-14

### Changed
- 群聊 Tab 分「群聊」与「通知号 · 公众号」两块展示
- 历史沟通数据启动时自动 repair（`sender_type`、标题/正文、demo 样例）
- 通知号卡片标题优先用号名（`sender_type=app` 时取发送者名）
- 移除卡片上的「高优」标签（已在重点对话 Tab 中）

## [1.7.19] - 2026-06-14

### Changed
- 沟通卡片统一三行布局：标题（人/群/邮箱 + 时间）→ 正文+回复（单行省略、悬浮全文）→ 标签行
- 标签顺序固定：分类 → 已读 → 其余；未回复时在正文行右侧占位
- 邮件正文格式 `【标题】正文`；群聊通知号标题用号名
- 文档：新增 [`docs/COMMUNICATION.md`](docs/COMMUNICATION.md)（概念、功能清单、测试要求）

## [1.7.18] - 2026-06-14

### Changed
- **发布任务** 标签点击直接打开加待办弹窗，移除单独的「＋ 待办」按钮

## [1.7.17] - 2026-06-14

### Added
- 沟通卡片 **展示已回复内容**（`reply_body`）；自动回复带 **【自动回复】** 前缀
- 编辑弹窗可填写回复正文 / 标记是否自动回复；审计通过时自动从草稿写入

## [1.7.16] - 2026-06-14

### Fixed
- 飞书 **话题群**（`chat_mode=topic`）误归入「点对点沟通」Tab；现与 `group` 一并归入群聊
- 启动/同步时自动 **repair** 历史消息的 `conv_type` / `chat_mode`

## [1.7.15] - 2026-06-14

### Fixed
- `recompute_all_visibility` 启动时 **不再** 对每条消息重跑 Hermes（仅重算可见性规则），避免 API 长时间卡在 startup

## [1.7.14] - 2026-06-14

### Fixed
- IM 同步调 Hermes 时 **commit 释放 SQLite 锁**，避免阻塞 API 启动（502）
- `get_db()` 增加 30s busy timeout

## [1.7.13] - 2026-06-13

### Added
- 看板 **访问密码**（`ONBOARDING_AUTH_PASSWORD`），登录后 **12 小时** session cookie
- 登录页 + API：`/api/auth/login|logout|status`；cron/脚本直连不受影响

### Changed
- U5：Hermes 对接使用 `HERMES_BASE_URL` + `HERMES_PASSWORD`（cookie 登录银狼）

## [1.7.12] - 2026-06-13

### Changed
- Hermes 分类对接 **bandwagon WebUI**（`HERMES_BASE_URL` + `HERMES_PASSWORD` cookie 登录）；文档明确 Hermes 与看板 **不同机**
- `docs/USER_ACTIONS.md` 增加 **明天待办清单**（按功能模块 + 完成状态）

## [1.7.11] - 2026-06-13

### Added
- **邮件** Tab 按 **已读·已回复** 四档分栏（与重点/群聊一致）
- 沟通卡片 **双击** 或菜单「编辑标签」：可改目的、已读/回复、高优、关联待办/目标、审计字段
- **发布任务** 目的卡片 **「＋ 待办」**：一键弹出新建待办（预填标题/详情/目标），保存后自动关联

### Changed
- 邮件 Tab 也支持 **沟通目的** 筛选；邮件卡片展示目的标签（不再仅显示「邮件」）

## [1.7.10] - 2026-06-13

### Fixed
- 沟通 **点对点聊天** Tab 黑屏：补全缺失的 `commIsAudited()` 定义
- 浏览器冒烟增加点击「点对点聊天」Tab 的检查

## [1.7.9] - 2026-06-13

### Changed
- 飞书 cron **每 5 分钟**（原 10 分钟），并加入 **`feishu_im_sync.py`** 自动拉取 IM 消息

## [1.7.8] - 2026-06-13

### Added
- 沟通主 Tab **未读数字** + **新消息红点**（点进 Tab 后红点消失；有更新再出现）
- `GET /api/communications/tab-stats`

## [1.7.7] - 2026-06-13

### Changed
- 重点对话 / 群聊通知：按 **已读·已回复** 四档分栏展示
- 点对点聊天：先分 **未自动回复 / 已自动回复**；已自动回复双列 **待审计 | 已审计**
- 待审计卡片支持 **通过/驳回** 按钮，可 **拖拽** 至已审计列

## [1.7.6] - 2026-06-13

### Added
- 沟通区 **四个主 Tab**：重点对话 / 点对点聊天 / 群聊通知 / **邮件**
- **邮件**（IMAP）：`email_client.py` + `POST /api/sync/email`
- 邮件展示条件：近 2 天、收件人是我、未读、未回复、非垃圾箱（仅拉 INBOX）

### Changed
- 移除「收件箱 + 子 Tab」双层结构；「待审计」改为独立按钮

## [1.7.5] - 2026-06-13

### Added
- **沟通看板过滤**：群聊默认仅展示 @我/@全体/回复我、通知、任务、待办/目标关联（medium+）
- **屏蔽群**：`PATCH /api/communications/chat-settings/{chat_id}`；屏蔽后仅 @/回复 才展示
- **移出看板**：`PATCH board_visible=false`（卡片菜单「移出看板」）
- `communication_visibility.py`：卡片消息可读化、规则 + Agent 分类入库时判定
- `POST /api/communications/recompute-visibility` 重算可见性

### Changed
- 飞书卡片/富文本消息提取可读标题（不再整段 JSON）
- 列表 API 默认 `board_visible=1`

## [1.7.4] - 2026-06-13

### Fixed
- **飞书 IM 消息拉取**：`start_time`/`end_time` 改为秒级 Unix 时间戳（此前误传毫秒，导致 `end_time is earlier than start_time`）
- `verify_release.sh`：IM sync 200 时校验非全 chat 失败

## [1.7.3] - 2026-06-13

### Added
- **对话轮次**（`communication_rounds.py`）：按发起者/回复边界分组；闭合轮次触发分类
- 分类 skill v1.1：输出 `todo_id` / `goal_id` / `link_confidence`；`previous_round` 仅上下文
- 待办优先、无待办再挂目标；沟通卡片展示关联标签

## [1.7.2] - 2026-06-13

### Fixed
- 目标页 **+** 按钮与新建弹窗未联通

### Changed
- 待办/目标弹窗：宽度 400px、可滚动、不超出屏幕
- 待办新建：状态/优先级/分类改为下拉；详情/截止日/关联目标默认收在「展开更多」
- 新建目标：按层级动态显示父/子目标选项；非常用字段默认收起

## [1.7.1] - 2026-06-13

### Added (reserved — not active)
- 自动回复管线占位：`auto_reply_flag`、`audit_status`、`auto_reply_draft`、`audit_note`
- `communication_auto_reply.py` + `skills/communication-auto-reply/SKILL.md`
- `GET /api/communications/auto-reply/config`；`audit_queue=true` 待审计列表
- 收件箱默认过滤含 `audit_status=pending`；UI「待审计」视图

## [1.7.0] - 2026-06-13

### Added
- **沟通模块**（飞书消息驱动）：三 Tab — 高优沟通 / 点对点 / 群聊沟通
- 沟通目的分类：`notify`（通知我）、`task`（发布任务）、`consult`（咨询答案）、`unclassified`（未分类）
- 已读/未读、已回复/未回复状态；渠道标签 `channel`（当前 `feishu`）
- Hermes skill `skills/communication-purpose/SKILL.md` + `communication_classifier.py`（agentd 优先，规则兜底）
- API：`GET/PATCH /api/communications`，`POST /api/sync/feishu-im`
- 默认视图：近两天 + 全部未读/未回复

## [1.6.2] - 2026-06-13

### Changed
- 目标卡片改为与待办相同的紧凑 Card 网格（`auto-fill` 小卡片 + meta-chip 行）

## [1.6.1] - 2026-06-13

### Added
- 目标/待办 **详情** 字段（最多 500 字）：表单内 TextArea 编辑，卡片/列表不展示，**悬浮标题**查看
- 目标双击或菜单「编辑」可改标题与详情
- 待办详情同步至飞书日程 `description`；飞书拉取回写 `note`

## [1.6.0] - 2026-06-13

### Changed
- **移除 Action（行动项）层**：数据模型简化为 `目标 → 待办`；原行动粒度由**短期目标**承担
- 删除 `/api/actions` 端点；待办不再含 `action_id`
- 待办默认分组改为「按目标」（单层 Collapse）
- 目标详情面板移除「行动项」区块；编辑/新建待办仅关联目标

### Migration
- 启动时自动迁移：补全 `goal_id`、删除 `action_id` 列与 `actions` 表

## [1.5.3] - 2026-06-13

### Added
- 待办页「含已完成/已放弃」开关右侧 **+** 按钮，支持新建待办（复用编辑表单）

### Changed
- 编辑弹窗 ChipPicker 选中态强化（金色描边、✓、未选项淡化）
- 待办卡片标题单行省略；截止日期有具体时间显示到分钟，否则显示「全天」

### Fixed
- `browser_smoke.sh` 结果解析（Playwright 输出格式）

## [1.5.2] - 2026-06-13

### Fixed
- 待办页黑屏：补回缺失的 `buildPrioritySelectOptions`（编辑弹窗 ChipPicker 引用未定义）

### Changed
- 验收文档：要求改代码后必须做浏览器 UI 回归（见 `docs/ACCEPTANCE.md` §零）

## [1.5.1] - 2026-06-13

### Fixed
- 待办页黑屏：补回缺失的 `PRIORITY_RANK` 常量（排序时 ReferenceError）

## [1.5.0] - 2026-06-13

### Added
- `DELETE /api/todos/{id}`；删除时同步移除飞书日程
- `PATCH /api/actions/{id}`（status: active/done/cancelled）
- 服务端 `domain` 枚举校验；`goal_id`/`action_id` 关联校验
- 飞书任务：看板从 done 改回 active 时 `reopen_task`
- 飞书日历：待办 done/abandoned 时删除日程事件
- 目标/详情面板统一 `meta-chip`；行动状态可点选切换

### Changed
- `personal` domain 启动迁移为 `life`
- 待办列表按 priority 语义排序（urgent→low）
- 废弃 `sync_todos.py` / `todos.json`（见 DOMAIN_MODEL §六）

## [1.4.0] - 2026-06-13

### Added
- [`docs/DOMAIN_MODEL.md`](docs/DOMAIN_MODEL.md)：实体关系、字段字典、概念混用说明、前端一致性清单
- 编辑待办：状态/优先级/分类改为 `ChipPicker` 气泡点选（与卡片回显一致）
- 看板编辑待办（title/ddl）即时回写飞书日历；新增 `feishu_calendar_id` 字段

### Changed
- 飞书日历拉取时持久化 `feishu_calendar_id`，便于后续 PATCH 日程

## [1.3.1] - 2026-06-13

### Changed
- 编辑待办：关联目标/行动移至表单底部
- 编辑待办：状态、优先级下拉选项使用与卡片一致的分色气泡
- 分类统一为工作 / 生活 / 学习（原「个人」显示并归并为「生活」）

## [1.3.0] - 2026-06-13

### Added
- 编辑待办时可选择「关联目标」与「关联行动」（行动随目标联动）
- URL hash 路由：刷新后停留在当前模块（如 `#todos`）

## [1.2.0] - 2026-06-13

### Added
- 待办「已放弃」状态（`abandoned`），数据库自动迁移
- 待办卡片：状态 / 优先级 / 分类分色标签（`meta-chip`）
- 编辑待办：截止日期改为 DatePicker（含时间），前后端格式校验
- 过期待办视觉标识（卡片红框 + 日程侧栏「已过期」分区）
- 日程侧栏重排：今天 → 已过期 → 其他；各分区按截止时间升序
- 左侧卡片列表各分组内按截止时间排序

### Fixed
- 编辑待办弹窗标题栏深色底块（统一 Modal 背景色）
- 待办 `domain` 字段 PATCH 可写

## [1.1.0] - 2026-06-13

### Added
- 飞书用户 OAuth：任务（我负责的）↔ 看板待办双向同步
- 飞书用户日历同步：个人日程 + 受邀会议 → 看板待办（`source=feishu`）
- `feishu_client.py` 共享库；`POST /api/sync/feishu-tasks|calendar|feishu`
- 服务器 cron：`/etc/cron.d/onboarding-feishu-sync`（每 10 分钟）
- 文档：`docs/ACCEPTANCE.md`、`scripts/verify_release.sh`

### Fixed
- OAuth v2 token 响应解析（顶层字段）
- refresh_token 轮换持久化（`.feishu_token.json`）
- systemd `EnvironmentFile` 加载 `.env`
- 日历同步从「应用机器人日历」改为「用户日历」

## [1.0.0] - 2026-06-13

### Added
- 工作看板 MVP：目标 / 待办 / 沟通 / 信息 / 产出 / 知识库 + AI 助手面板
- FastAPI + SQLite 后端；goals → actions → todos 三层模型
- 目标 `abandoned` 状态；待办分组、日程侧栏、编辑/删改
- 飞书日历（tenant token，应用日历）初版同步
- Git 作为唯一源码（`ef9c6c3` baseline from server snapshot）
