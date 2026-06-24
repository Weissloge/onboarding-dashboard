# 资讯模块（⬡ 资讯）

> UI 名称：**资讯**（原「信息」）。路由 `#intel`（兼容 `#info`）。  
> **展示顺序（上→下）：** 工作·行业 → 公司 → 生活

---

## 一、产品定位

汇总**被动收到**与**主动拉取**的信息，与 **◎ 沟通**（别人发给我的消息）区分：

| 模块 | 内容 |
|------|------|
| **沟通** | 飞书/邮件等对话与通知，需回复或处理 |
| **资讯** | 公司动态、行业情报、生活兴趣 — 阅读、关联目标/待办，读后可选沉淀知识库 |

---

## 二、三类资讯

### 1. 工作 · 行业（`tier=work`，最上）

| 来源 | 说明 | 阶段 |
|------|------|------|
| **指定消息源** | 用户配置的 RSS、站点、关键词订阅 | P2 |
| **AI Web Search** | 根据当前目标/待办与关注领域，每日搜索汇总 | P3 |

### 2. 公司（`tier=company`，中间）

| 来源 | 说明 | 阶段 |
|------|------|------|
| **OA 消息** | 公司内部 OA 资讯 | P2 |
| **开放渠道** | 官网、公众号、主流新闻渠道 | P2 |
| **Web Search** | 指定公司名/关键词搜索 | P3 |
| **沟通晋升** | 沟通里「通知类」消息（群通知、公司公众号），AI 判定为公司动态 → 自动写入资讯 | P3 |

**已配置推荐源（v1.7.96）— 企朋 / YCloud 生态**

| ID | 名称 | 监控范围 |
|----|------|----------|
| `src-ycloud` | YCloud | 官网 + helpdocs 更新日志 + docs API changelog；含 `/id/` 印尼本地化页 |
| `src-qipeng` | 浙江企朋网络 | 集团母公司官网与新闻 |
| `src-yunpian` | 云片 | 云通讯（国际短信/出海/数据出境） |
| `src-simboss` | SIMBOSS | 物联网卡 / 国际物联卡出海 |
| `src-qipeng-group-media` | 行业报道 | 36氪、机器之心、虎嗅等第三方媒体报道 |
| `src-qipeng-overseas` | **海外业务** | 印尼、东南亚、中东、非洲等出海动态；YCloud 雅加达招聘/伙伴、云片国际短信、SIMBOSS 全球物联；Tech in Asia 等 SEA 媒体 |

Path A Agent 并行补扫与 `intel_sources_catalog.RECOMMENDED_COMPANY_SOURCES` 对齐；`is_focus` 默认开启 YCloud、行业报道与海外业务源。

**纳入标准（工作 / 公司 / 生活统一）**

| 条件 | 说明 |
|------|------|
| **时间窗** | `published_at`（或标题/snippet 推断发布时间）须在近 **N** 天内；N = `INTEL_RETENTION_DAYS` / `INTEL_LIST_DAYS`（默认 **7**） |
| **未入过列表** | `external_id` 不在 `intel_seen_external`（曾入库即永久去重，含 T+7 purge、沉淀知识库后删除的行） |
| **去重键** | B站 `bili:{BV}` · RSS `rss:{source}:{hash}` · 搜索/官网 `web:{domain}:{slug}` · 沟通晋升 `comm:{id}` |

公司 tier 与工作 tier 共用上述规则；Agent Path A / RSS / B站脚本均传入 `retention_days` 与 `existing_external_ids`（来自 `known_intel_external_ids`）。

### 3. 生活（`tier=life`，最下）

| 来源 | 说明 | 阶段 |
|------|------|------|
| **指定范围/源** | 用户配置的生活关键词与订阅源 | P2 |
| **AI Search** | 按生活关键词每日搜索 | P3 |

---

## 三、数据模型（`intel_items`）

| 字段 | 说明 |
|------|------|
| `id` | 主键 `i*` |
| `tier` | `work` / `company` / `life` |
| `title` | 标题 |
| `summary` | 摘要（列表展示） |
| `body` | 全文 |
| `source_url` | 原文链接 |
| `source_name` | 来源显示名（如 OA、官网、公众号名） |
| `source_type` | `oa` / `official_site` / `wechat_mp` / `rss` / `web_search` / `comm_promote` / `manual` / `bilibili` |
| `read_status` | `unread` / `read` |
| `read_at` | 首次标已读时间（ISO8601） |
| `listed_at` | 进入资讯列表时间（首次入库） |
| `is_focus` | 重点关注（AI 或人工） |
| `todo_id` / `goal_id` | 关联待办/目标 |
| `link_confidence` | 关联置信度 |
| `communication_id` | 若从沟通晋升，保留溯源 |
| `external_id` | 去重键 |
| `published_at` / `fetched_at` | 发布时间 / 入库时间；**skill 成稿**时 summary 以 `YYYY年M月D日发布，` 开头，UI 卡片亦展示 |

配置表 **`intel_sources`**：每类 tier 的消息源（URL、关键词、cron）。

**已内置源（v1.7.45+）**

详见 [`intel_sources_catalog.py`](../intel_sources_catalog.py) — 来自 152 期 AI 大模型周报域名统计 + 策展。

| 层级 | 代表来源 |
|------|----------|
| 聚合 | Akinokoe B站「AI 大模型周报」 |
| 一等 | OpenAI · Anthropic · Google/DeepMind · Meta · Mistral · xAI · Qwen · Seed · DeepSeek · Claude |
| 二等 | Hugging Face · NVIDIA · Thinking Machines · Nous/Hermes |
| 三等 | Stanford AI Index · arXiv cs.AI（经 Agent 过滤） |

**同步方式（v3 — Skill + internal API）**

```
cron → intel_agent_sync.py → invoke onboarding-intel-sync（仅此一步）

Skill 内（intel-api.sh → /api/internal/intel/*）：
  ① seed 源表（可选幂等）
  ② GET context（sources / seen ids / goals / todos）
  ③ POST purge 过期
  ④ 扫源 · 判新 · 策展 · 中文
  ⑤ POST items/batch 写库（校验失败最多再 batch 1 次）
  ⑥ 回复一行摘要 JSON
```

- **显式触发**：仅 `/onboarding-intel-sync` 或 cron；**勿**自动路由（见 skill description）
- **`INTEL_API_TOKEN`**：Hermes（bandwagon）与看板 `.env` **须一致**
- **`HERMES_AUTO_APPROVE=1`**：经 [`HERMES_HEADLESS_GUARD.md`](./HERMES_HEADLESS_GUARD.md) 自动审批/澄清（破坏性操作仍 DENY）
- **写库字段（v1.7.117+）**：`source_name` 必填（服务端可从 `external_id` 补全）；summary 须完整句式、以句号收束
- **`INTEL_HERMES_TIMEOUT`** 默认 **900s**；legacy v2：`INTEL_SYNC_LEGACY=1`
- 增补源：skill 内 `POST /api/internal/intel/sources`（不必改 Python catalog 发版）
- catalog 默认清单仍在 `intel_sources_catalog.py`，由 skill 调 `sources/seed` 灌库

**列表生命周期（v1.7.93+，多规则）**

| 规则 | 默认 | 说明 |
|------|------|------|
| `listed_at` | 首次入库 | 进入资讯列表时记录，同步/更新不重置 |
| 未读 | 可见至 T+7 | 自 `listed_at` 起最多 7 天 |
| 已读 | T+1 默认隐藏 | 自 `read_at` 起 1 天后移出主列表 |
| 已读归档 | T+1～T+7 | 主列表点 **「已读归档」** 查看（`GET /api/intel?view=archive`） |
| 物理删除 | T+7 | 同步时 purge，`listed_at` 超窗则删（已读/未读相同） |
| 沉淀知识库 | 立即 | 成功 promote 后从 `intel_items` 删除；长期留存靠知识库 + 飞书 docx |

环境变量：`INTEL_LIST_DAYS` / `INTEL_RETENTION_DAYS`（默认 **7**）、`INTEL_READ_HIDE_DAYS`（默认 **1**）。

**关注领域与信息源维护（v1.7.110+）**

| 改什么 | 文件 |
|--------|------|
| 新增/改 URL、search_queries | [`intel_sources_catalog.py`](../intel_sources_catalog.py) |
| 登记源属于哪个领域 | [`intel_focus_areas.py`](../intel_focus_areas.py) |
| 人类可读清单 | [`INTEL_SOURCES_REGISTRY.md`](INTEL_SOURCES_REGISTRY.md)（`python3 scripts/intel_sources_registry.py --write` 生成） |

检索：

```bash
python3 scripts/intel_sources_registry.py --list-areas          # 所有领域
python3 scripts/intel_sources_registry.py --area voice-ai       # 某领域下有哪些源
python3 scripts/intel_sources_registry.py --validate            # catalog 与 mapping 是否同步
```

同步 context API 含 `focus_areas_registry`；另 `GET /api/internal/intel/focus-areas`。

**关注领域（策展辅助）**

`user_focus` 仅辅助 skill 过滤；一等源见上表。可设 `INTEL_USER_FOCUS` 覆盖。

- **摘要**：卡片 `summary` 为 80~200 字主题概括；`body` 为 bullet 要点（无 URL）
- 手动：`POST /api/sync/intel` 或资讯页「同步资讯」
- Hermes skill：[`onboarding-intel-sync`](../skills/intel-sync/SKILL.md)、[`onboarding-intel-summarize`](../skills/intel-summarize/SKILL.md)

**Path A 获取瀑布（v1.7.100，无 RSS 源 / 含公司 tier）**

每个源一个 Hermes Worker（skill `onboarding-intel-official-search-one` v1.2.0）。**三级瀑布逻辑全在 skill 内**；看板 Python 只传 `source` + `fetch_policy`（`browser_cdp_url` 可省略，由 Hermes 主机 `browser.cdp_url` 提供，bandwagon 为 `http://127.0.0.1:9222`）。

按序兜底：

1. **`web_search`** — 关键词/站点搜索（最多 2 次）
2. **`web_extract`** — 抓 `homepage` + changelog/update-log 等 `fetch_urls`（最多 3 URL）；可选 `ark-web-parse` skill
3. **`browser_cdp` connect + `browser_navigate` + `browser_snapshot`** — SPA/反爬页（Hermes 须配置 `browser.cdp_url` 且未禁用 browser toolset）

输出 JSON 含 `fetch_tried` 记录实际走过的档。三档仍无近 N 天合格条目 → 该源本轮空结果。单源超时默认 300s（`INTEL_AGENT_SOURCE_TIMEOUT`）。

---

## 四、交互

- **已读/未读**：PATCH `read_status`
- **重点关注**：PATCH `is_focus`；后续由 AI + 用户关注清单自动打标
- **沉淀知识库**（v1.7.90+）：选飞书云文档文件夹 → 本地索引 + docx（飞书作长期库）；**成功后资讯条目立即移除**。见 [`KNOWLEDGE.md`](./KNOWLEDGE.md) §三
- **UI 注意**：Ant Design `Modal` 的 `footer` 在 `open=false` 时仍会求值，访问 `detail.*` 须写 `detail && …`（v1.7.92 曾因此导致 `#intel` 黑屏）
- **发布日期展示（v1.7.128+）**：卡片/详情用全局 `formatDate(iso)` 格式化 `published_at`；**勿**只在子组件内局部定义（v1.7.130 曾因此导致 `#intel` 黑屏）
- **定时任务**：cron 每天 **09:30、15:00、19:00** 跑 `intel_agent_sync.py`（见 [`deploy/onboarding-intel-sync.cron`](../deploy/onboarding-intel-sync.cron)）

---

## 五、与沟通的协作

**手动晋升（v1.7.42）**

- 沟通卡片菜单 / 编辑弹窗 → **「加入公司资讯」**
- 写入 `intel_items`（`tier=company`，`source_type=comm_promote`，`communication_id` 溯源）
- 同一条沟通重复操作不会重复入库（`external_id=comm:{id}`）

**AI 自动晋升（P3，待做）**

```
沟通 (channel=feishu/email, purpose=notify)
    → AI: 是否公司动态? (tier=company)
    → 是 → upsert intel_items (source_type=comm_promote, communication_id=…)
    → 否 → 留在沟通 Tab
```

群聊/公众号通知在沟通展示；判定为公司资讯的副本进入资讯「公司」区（不删除沟通原记录）。

---

## 六、实现阶段

| 阶段 | 内容 | 状态 |
|------|------|------|
| **P1** | 重命名、表结构、API、三栏 UI、已读/重点 | v1.7.41 |
| **P2** | 推荐信息源 seed + Hermes Agent 策展同步 | v1.7.45 |
| **P3** | 沟通→资讯 AI 晋升 + 每日 Web Search | 待做 |
| **P4** | 读后沉淀 → 知识库 | ✅ v1.7.90+ |

---

## 七、API

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/intel` | 列表；`tier` / `read_status` / `focus=1` |
| GET | `/api/intel/stats` | 未读/分 tier 统计 |
| PATCH | `/api/intel/{id}` | 已读、重点、关联 |
| POST | `/api/sync/intel` | 触发源同步（cron 同脚本） |
| POST | `/api/communications/{id}/promote-intel` | 手动将沟通晋升为公司资讯；body `{ "tier": "company" }` |
