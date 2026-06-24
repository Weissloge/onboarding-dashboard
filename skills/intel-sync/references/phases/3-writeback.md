# Phase 3 · 写回与摘要

1. 将 curated `items` 数组 POST batch（≤15 条/批）：  
   `bash …/intel-api.sh POST /api/internal/intel/items/batch '{"items":[…],"dry_run":false}'`  
   若 batch 返回 `rejected>0` 且未 dry_run → **修正后最多再 batch 一次**（整轮 skill 内写库尝试 ≤2 次）。

2. 最终回复**仅一行 JSON**（严格）：  
   `{"ok":true,"created":N,"updated":N,"purged":P,"rejected":R,"configured_sources":S,"skill_attempts":A,"notes":"≤80字"}`

3. `ok=false` 仅当：API 不可达、或 0 条写入且扫源/策展完全失败。

4. 可选临时文件与收尾 rm：见 [`references/temp-files.md`](./temp-files.md)。
