# 资讯 · 领域与信息源

**不要在这里手改表格。** 维护入口：

1. 源配置 → [`intel_sources_catalog.py`](../../intel_sources_catalog.py)
2. 领域归属 → [`intel_focus_areas.py`](../../intel_focus_areas.py)
3. 生成清单 → `python3 scripts/intel_sources_registry.py --write`

完整人类可读清单：[`docs/INTEL_SOURCES_REGISTRY.md`](../../docs/INTEL_SOURCES_REGISTRY.md)

```bash
python3 scripts/intel_sources_registry.py --list-areas
python3 scripts/intel_sources_registry.py --area voice-ai
```

Skill 同步时 `GET /api/internal/intel/context` 含 `focus_areas_registry`，可回答「现在有哪些领域、各扫哪些源」。

`user_focus`（[`intel_user_focus.py`](../../intel_user_focus.py)）仅辅助策展过滤，不能替代定向源。
