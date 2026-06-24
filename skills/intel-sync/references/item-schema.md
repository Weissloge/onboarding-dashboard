# Item JSON 字段

| 字段 | 要求 |
|------|------|
| `tier` | `work` / `company` / `life` |
| `title` | **`{品牌} - {中文总结}`**（中间 ` - `）；品牌取自 `source_name`，**禁止**把 OpenAI/MiniMax/Claude 等译成中文；arXiv 例外见下；4~300 字 |
| `source_name` | **必填**，与 context.sources 中该源的 `name` 一致（如 `OpenAI`、`arXiv cs.AI`） |
| `source_url` | 原文链接（有则填） |
| `source_type` | `rss` / `bilibili` / `official_site` / `web_search` / … |
| `external_id` | 去重键，必填；RSS 形如 `rss:src-openai:<hash>` |
| `published_at` | ISO8601，**必填**（取自 RSS/官网/论文页；勿用入库时间冒充） |
| `summary` | **80~200 字**；**必须以 `YYYY年M月D日发布，` 开头**（与 `published_at` 同一天）；随后完整句式、主语明确、以 **。** 收束 |
| `body` | **字符串**（非 JSON 数组）；bullet 要点用 `\n` 连接，无 URL；**首条固定** `• **发布时间**：YYYY年M月D日`（与上同日期） |

**标题示例（好）：** `OpenAI - 企业版 ChatGPT 新增支出管控与预算预警`

**标题示例（差）：** `开放人工智能发布支出管控功能`（品牌被翻译、缺 ` - ` 分隔）

**摘要示例（好）：**「2026年6月20日发布，OpenAI 发布 ChatGPT Enterprise 支出管控功能，支持预算上限与用量预警，便于企业规模化管控 AI 成本。」

**摘要示例（差）：**「发布支出管控功能 支持预算 便于企业管控成本。」（缺发布日期、无主语）

**arXiv 源（`src-arxiv-survey`）**：标题须 **`{主题}论文发布`**，禁止产品「上线/预览版发布」措辞；详见 [`arxiv-curate.md`](./arxiv-curate.md)。

服务端 `intel_validate` 会拒：非中文、链接堆砌、**缺 source_name / published_at**、摘要缺发布日期前缀/无句号/与标题雷同。

## intel-api.sh 路径

```bash
API="${HERMES_HOME}/skills/onboarding/scripts/intel-api.sh"
$API GET /api/internal/intel/context
$API POST /api/internal/intel/purge '{}'
$API POST /api/internal/intel/items/batch '{"items":[],"dry_run":false}'
```

环境变量：`ONBOARDING_API_URL`、`INTEL_API_TOKEN`（Hermes `.env` / bandwagon）。
