# Phase 2 · 扫源与策展

0. **B 站源优先（必做，不可跳过）** — 在 RSS/官网之前处理所有 `source_type=bilibili` 源（如 `src-bili-ai-weekly`）：
   - 从 context.sources[].config 取 `seed_bvid`、`title_keywords`、`up_name`。
   - 按 `web-content-harvesting` skill 的 **B站视频** 流程：用 `seed_bvid` 拉 ugc_season 合集列表，筛近 **retention_days** 天内、标题含关键词、且 `external_id=bili:{BV}` **不在** `existing_external_ids` 的条目。
   - 每条产出简体中文成稿（见 `item-schema.md`）；`source_name` 取源 `name`。
   - **勿**用 `web_search` 代替 B 站 API/合集页；B 站与 RSS 分开计数，B 站新期不受下方「最多 15 条」RSS 配额挤压（B 站最多 5 条/轮）。

1. 遍历 context 中其余 **enabled** 源（见 `references/source-scan.md`）。
2. **跳过** `external_id` 已在 `existing_external_ids` 的条目。
3. 只保留近 **retention_days** 天内、与 `user_focus`（见 `references/user-focus.md`）/ goals / todos 相关的**重大**更新。
4. 每条产出 `title` / `summary` / `body`（见 `references/item-schema.md`）：
   - **`title` 格式 `{source.name} - {中文一句话总结}`**（arXiv 除外）；品牌名用 catalog 原文（OpenAI、MiniMax、Claude…），**禁止**译成「开放人工智能/迷你麦/克洛德」等。
   - **`published_at` 必填**；`summary` 以 **`YYYY年M月D日发布，`** 开头；`body` 首条为 **`• **发布时间**：YYYY年M月D日`**。
   - **summary 必须写清主语**（谁/哪篇论文/哪个机构），完整句子；**source_name 必填**（从 context.sources 取 `name`）。
5. **`src-arxiv-survey`**：按 [`references/arxiv-curate.md`](../arxiv-curate.md) 策展（标题 `{主题}论文发布`、跳过纯复述旧产品论文）。
6. 无 feed 源按 `onboarding-intel-official-search-one` 三级瀑布（**不含**已在步骤 0 处理的 bilibili 源）。
7. **增补源**：若需新增订阅，  
   `bash …/intel-api.sh POST /api/internal/intel/sources '{"id":"src-…",…}'`  
   然后重新 GET context 或本地合并 config。

最多 **15** 条候选；过滤说明写入 `notes`。
