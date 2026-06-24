# onboarding-intel-sync Changelog

## 3.0.9 - 2026-06-23

- 新增 `references/temp-files.md`：可选临时 JSON 路径 `/tmp/onboarding-intel-{token}.json`；与看板 headless guard 白名单对齐

## 3.0.8 - 2026-06-23

- `item-schema`：`body` 必须为字符串（bullet 用 `\n` 连接），禁止 JSON 数组（避免 batch API 500）

## 3.0.7 - 2026-06-23

- 标题规范：`{品牌} - {中文总结}`；品牌用 catalog 约定名（OpenAI/MiniMax/Claude 等），禁止中文音译

## 3.0.6 - 2026-06-22

- Phase 2 步骤 0：**B 站源必扫**（优先于 RSS；不受 15 条 RSS 配额挤压；最多 5 条/轮）
- `related_skills` 改为 `web-content-harvesting`（原 `bilibili-video-extract` 已合并）

## 3.0.5 - 2026-06-20

- 全条目：`published_at` 必填；summary 以「YYYY年M月D日发布，」开头；body 首条为发布时间
- 新增 `references/arxiv-curate.md`：arXiv 标题 `{主题}论文发布`；跳过复述 ≥14 天前已上线产品的纯技术报告

## 3.0.4 - 2026-06-19

- `item-schema`：`source_name` 必填；summary 要求主语明确、完整句式
- `phases/2-scan-curate`：强调从 context.sources 填来源名

## 3.0.3 - 2026-06-18

- 领域清单改由 `intel_focus_areas.py` + `docs/INTEL_SOURCES_REGISTRY.md` 维护

## 3.0.2 - 2026-06-18

- `user-focus.md`：一等源在 catalog，user_focus 仅辅助策展

## 3.0.1 - 2026-06-18

- 扩展 `user_focus` 与 `references/user-focus.md`

## 3.0.0 - 2026-06-18

- **v3 全链路**：扫源/判新/增补源/写库经 `intel-api.sh` + internal API；Python/cron 仅 invoke skill
- **显式触发**：description 标明 Cron 专用，禁止自动路由
- **渐进披露**：Workflow → `references/phases/` + `item-schema` + `source-scan`
- skill-arbiter §B 修订

## 2.1.0 - 2026-06-18

- Skill 全权扫源；Python 校验写库
