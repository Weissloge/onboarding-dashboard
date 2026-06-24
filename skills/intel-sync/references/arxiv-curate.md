# arXiv 源策展（`src-arxiv-survey`）

> 源类型：`rss` · feed `https://rss.arxiv.org/rss/cs.AI`  
> 噪声大；**只收**与 user_focus / 大模型 / Agent 强相关的**新论文**，不当产品新闻推。

## 标题（硬性）

- 格式：**`{主题关键词}论文发布`**，必须以 **「论文发布」** 四字结尾。
- **禁止**用「发布」「上线」「预览版推出」「官宣」等产品/新闻措辞。

| 好 | 差 |
|----|-----|
| DeepSeek-V4 百万 token 上下文效率论文发布 | DeepSeek-V4 预览版发布 |
| Agent 自主搜索测试时扩展效率论文发布 | OpenAI 发布新模型 |

主题关键词取论文核心贡献（架构/任务/指标），勿复读英文题目。

## 摘要与正文

- `summary` 必须以 **`YYYY年M月D日发布，`** 开头（日期来自 RSS `pubDate` / 论文页，与 `published_at` 一致）。
- 第一句主语写论文作者机构或主题，说明是 **arXiv 技术报告**，不是产品上线。
- `body` 首条 bullet 固定：**`• **发布时间**：YYYY年M月D日`**

## 去重与过滤

1. 若 `external_id` 已在 `existing_external_ids` → 跳过。
2. 若论文**仅**复述某产品/模型在 **官方 blog/API 已发布 ≥14 天** 的同一版本（无新架构/新 benchmark/新能力）→ **跳过**，`notes` 写「arXiv 复述旧闻：…」。
3. 仍须满足近 `retention_days` 天、`user_focus` 相关、简体中文成稿。

## 字段

| 字段 | 要求 |
|------|------|
| `source_name` | `arXiv cs.AI`（或 `机构名 / arXiv cs.AI`） |
| `source_type` | `rss` |
| `external_id` | `rss:src-arxiv-survey:{hash}` |
| `published_at` | 论文 RSS/页面日期，ISO8601，**必填** |
