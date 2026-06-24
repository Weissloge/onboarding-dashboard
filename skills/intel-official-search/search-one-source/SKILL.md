---
name: onboarding-intel-official-search-one
description: 单源资讯检索 — skill 内顺序执行 web_search → web_extract → browser，输出 0~1 条 JSON
version: 1.2.1
requires_tools: []
requires_toolsets: []
related_skills: [onboarding-intel-official-search, unified-web-search, ark-web-parse]
---

# Intel Official Search — 单源 Worker（三级瀑布 · 全在 skill 内）

> **你是并行补扫中的一个 Worker**。只负责 **一个** `source`。
> **所有抓取逻辑必须在本 skill 内按序完成**（禁止把档2/档3留给看板 Python 或下回合）。
> 完成后 **只输出一行 JSON**。

## 输入 JSON

| 字段 | 说明 |
|------|------|
| `source` | `{id, name, homepage, domains[], search_queries[], publication_paths[], fetch_urls[], priority, tier?}` |
| `fetch_policy` | `{browser_cdp_url?, max_search?, max_extract_urls?}` — 见下 |
| `user_focus` | 关注领域 |
| `retention_days` | 默认 7（= `INTEL_RETENTION_DAYS`） |
| `existing_external_ids` | 永久去重键（曾入库即跳过） |

**`fetch_policy` 默认（输入未给时用）：**

| 键 | 默认 |
|----|------|
| `browser_cdp_url` | （省略）→ 用 Hermes `browser.cdp_url` / 会话 CDP；bandwagon 生产为 `http://127.0.0.1:9222` |
| `max_search` | 2 |
| `max_extract_urls` | 3 |

---

## 执行合约（单会话内顺序跑完，禁止跳档）

### 步骤 0 · 准备 URL 列表

从 `source.fetch_urls` 取 URL；若空则按 `homepage` + `publication_paths` 拼接。最多 `fetch_policy.max_extract_urls` 个，写入 mental list `extract_urls`。

### 步骤 1 · 档1 `web_search`（发现）

1. 从 `source.search_queries` 选最精准一条发起 `web_search`（**最多** `fetch_policy.max_search` 次，无结果则换下一条）。
2. **company 源**：按 `search_queries` 原样搜（可含第三方媒体）。
3. **work 源**：优先 `site:{domains[0]}` + 近 `{retention_days}` 天。
4. 若某条结果已满足「筛选」→ 跳到 **步骤 4**（不必走档2/3）。

### 步骤 2 · 档2 `web_extract`（网页抓取）

**触发**：档1 无合格结果。

对 `extract_urls` 依次调用 **`web_extract`**（每个 URL 一次）：

1. 读正文 / 链接列表，找 **近 `retention_days` 天** 的更新、changelog、新闻。
2. 正文为空或 SPA → 记下该 URL，留给档3。
3. 可选：`web_extract` 仍失败且 **`ark-web-parse` skill** 可用 → `skill_view` 后按其 Workflow 解析（**仍算档2**，最多 1 URL）。

若得到合格条目 → **步骤 4**。

### 步骤 3 · 档3 `browser_*`（渲染）

**触发**：档2 对某 URL 仍无可用正文。

1. **连接 CDP（必须先做）**  
   - 若会话有 **`browser_cdp`**：connect URL = `fetch_policy.browser_cdp_url`（若省略则用 Hermes 配置 `browser.cdp_url`，bandwagon 为 `http://127.0.0.1:9222`）。  
   - 若无 `browser_cdp` 但有 **`browser_navigate`**：假定 CDP 已由服务端配置；直接 navigate。  
   - 若两者皆无 → `fetch_tried` 记录 `browser_unavailable`，**步骤 5**。

2. 对档2 失败的最有希望 URL：`browser_navigate` → `browser_snapshot`（`full=true` 若 compact 无日期线索）。

3. 从 snapshot 文本筛选近 `retention_days` 天的更新；有则 **步骤 4**。

### 步骤 4 · 筛选 + 中文摘要

保留 **0 或 1 条**，须同时满足：

- 发布时间在近 `retention_days` 天内
- **work**：frontier 模型 / Agent / MCP / 重大产品
- **company**：产品/API、融资/合作、WhatsApp/Meta、云通讯/物联网、海外落地
- 非股价、非八卦、非纯转载
- `external_id` ∉ `existing_external_ids`
- URL 域名 ∈ `source.domains` 或权威行业媒体原文

字段（**全部简体中文**，见下）：

- `title` ≤60 字，中文标题（禁止英文标题或「Introducing …」原文）
- `summary` 80~150 字中文摘要；`body` 1~3 条中文 bullet（无 URL）
- 抓取到英文正文时：**理解后用中文写**，不得复制英文段落
- `source_type`：档1=`web_search`；档2/3=`official_site`
- `tier` = `source.tier`（默认 `work`）
- `external_id` = `web:{domain}:{slug}`

### 步骤 5 · 输出 JSON

`fetch_tried` 数组记录实际走过的档：`web_search` / `web_extract` / `browser` / `browser_unavailable`。

---

## 输出示例

无命中：

```json
{"items":[],"source_id":"src-ycloud","searched":2,"fetch_tried":["web_search","web_extract","browser"],"notes":"web_search×2无；extract 3 URL 无近7天；browser snapshot 无新内容"}
```

有命中：

```json
{"items":[{"tier":"company","title":"…","summary":"…","body":"• **要点**：…","source_url":"https://…","source_name":"YCloud","source_type":"official_site","read_status":"unread","is_focus":true,"external_id":"web:helpdocs.ycloud.com:…","published_at":"ISO8601"}],"source_id":"src-ycloud","searched":1,"fetch_tried":["web_extract"],"notes":""}
```
