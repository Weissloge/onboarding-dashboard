# 扫源规则（按 source_type）

| type | 做法 |
|------|------|
| `rss` / `official_site` + `feed_url` | `web_extract` feed；`external_id=rss:{source_id}:{hash}` |
| `bilibili` | **必扫**（Phase 2 步骤 0）：`config.seed_bvid` → ugc_season 合集 API/页面列近期集；`external_id=bili:{BV}`；流程见 Hermes `web-content-harvesting`（原 `bilibili-video-extract` 已合并） |
| 无 feed | `web_search` → `web_extract` → browser；`external_id=web:{domain}:{slug}` |

**已更新判定**：近 N 天内有新 `external_id` 且不在 `existing_external_ids`。

**last_sync_at**：写库成功后可选 PATCH 源（v3.1）；当前以条目 `external_id` 去重为准。
