# Phase 1 · 准备

1. **Seed 源表**（幂等）  
   `bash "${HERMES_HOME}/skills/onboarding/scripts/intel-api.sh" POST /api/internal/intel/sources/seed`

2. **读上下文** — 保存 JSON 供后续步骤  
   `bash …/intel-api.sh GET /api/internal/intel/context`  
   含：`sources`、`existing_external_ids`、`retention_days`、`goals`、`todos`、`user_focus`

3. **Purge 过期**  
   `bash …/intel-api.sh POST /api/internal/intel/purge`  
   记录返回的 `purged` 供最终摘要。

4. 若用户 instruction 含 `dry_run=true` → 全程 batch 写库时 `"dry_run":true`。
