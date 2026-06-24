# 临时文件（可选 · 仅 intel-sync）

**主路径不变**：策展结果经 `intel-api.sh POST …/items/batch` 写库；最终**一行 JSON 摘要**直接输出在回复里。**不依赖**临时文件也能完成同步。

若中间步骤确实需要落盘（例如 items 较多、分批整理），**仅**允许下列格式：

## 允许的路径（单文件）

```
/tmp/onboarding-intel-{token}.json
```

- `{token}`：小写字母、数字、连字符，**4~64 字符**（例：`sync-20260623-a1b2`）
- ✅ `/tmp/onboarding-intel-sync-20260623-a1b2.json`
- ❌ `/tmp/intel-*.json`、`/tmp/test_intel*.py`、任意通配符 `*` / `?`
- ❌ `/opt/onboarding-dashboard/`、`data.db`、Hermes workspace 外其它路径

## 收尾清理

写库成功并输出最终摘要 JSON 后，可删除**本轮创建的单文件**：

```bash
rm -f /tmp/onboarding-intel-sync-20260623-a1b2.json
```

- **禁止** `rm … *` 或一次删多个通配路径
- 若未创建临时文件，**勿**执行 rm

## 与 headless guard 对齐

看板 `hermes_headless_guard` 仅对上述 **`/tmp/onboarding-intel-…json` 单文件** 的 `rm -f` 自动 ALLOW；其它删除仍 DENY。
