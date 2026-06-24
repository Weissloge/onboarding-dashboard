# Hermes 后台 Agent 守护（Headless Guard）

> **模块：** `hermes_headless_guard.py` · **入口：** `hermes_client.run_headless_skill()`  
> **版本：** v1.7.118+

看板在 **无人值守** 场景下自动起的 Hermes Agent（cron、分类、资讯、邮件、未来各类自动判断）统一经本服务处理 **approval（审批）** 与 **clarify（澄清）**，避免 Agent 卡在等待人工点击。

**不适用：** AI 工作助手侧栏 — 用户在 WebUI iframe 内 **手动** 点审批；见 [`AI_ASSISTANT.md`](./AI_ASSISTANT.md)。

---

## 一、适用范围

| 场景 | 入口 | Headless Guard |
|------|------|----------------|
| 资讯 cron | `intel_hermes.run_intel_sync_v3` → `run_headless_skill` | ✅ |
| 飞书沟通分类 | `communication_classifier` → `run_headless_skill` | ✅ |
| 邮件分类 | `email_classifier` | ✅ |
| 资讯/知识库摘要 | `intel_summarize` / `knowledge_summarize` | ✅ |
| **咨询自动回复** | `communication_auto_reply` → `run_headless_skill`（`context_suffix=auto-reply`） | ✅ |
| 未来自动判断等 | 新建模块 → **`run_headless_skill`** | ✅ |
| AI 工作助手侧栏 | `assistant_service` → `stream_chat_events` | ❌ 透传 UI |

**原则：** 除侧栏主动对话外，凡看板 Python **自动创建临时会话**（标题 `onboarding:<skill>@时间戳`）的后台任务，都应走 `run_headless_skill`（调一次 skill、拿结果），不要自行拼 SSE 审批逻辑，不要多轮对话。完整设计约束见 [`DEVELOPMENT.md` §四](./DEVELOPMENT.md#hermes-调用原则看板设计约束)。

---

## 二、架构

```
cron / API 触发
    │
    ▼
hermes_client.run_headless_skill("onboarding-<skill>", instruction)
    │  POST /api/chat/start → SSE
    │  v1.7.118+：多轮 tool 结束后轮询 /api/session 取最终 assistant 正文（勿在首个 done 截断）
    ▼
hermes_headless_guard.handle_sse_event + drain_pending_interactions
    ├─ event: approval → 非删除类 **全部 ALLOW session**（execute_code/terminal/network/git/write…）
    │                  → 仅 delete/破坏性 **DENY**
    ├─ event: clarify   → 按 workflow 模板自动回复
    └─ 轮询 /api/approval/pending · /api/clarify/pending（SSE 漏事件时补响应，防 BLOCKED 超时）
    │  v1.7.134+：SSE 读流期间后台线程每 ~0.35s 轮询 pending（Agent 阻塞在 clarify/approval 时 HTTP 流无 chunk）
    │
    ▼
skill 内脚本（intel-api.sh / **agent-api.sh** / board-api.sh …）→ 看板 internal API
```

**向后兼容：** `hermes_auto_approval.py` 现为薄 re-export；旧代码可继续 `import hermes_auto_approval`，新代码请用 `hermes_headless_guard`。

---

## 三、开发者用法

### 3.1 标准调用（推荐）

```python
from hermes_client import run_headless_skill

answer, _ = run_headless_skill(
    "onboarding-my-new-skill",
    user_instruction='{"task": "judge", "payload": {...}}',
    timeout=300,
    runtime_note="cron nightly",
    context_suffix="judge",  # 可选，便于日志与 clarify 模板匹配
)
```

`invoke_skill(...)` 与上等价，保留仅为兼容现有调用方。

### 3.2 注册新工作流的 clarify 文案

```python
from hermes_headless_guard import register_workflow_clarify

register_workflow_clarify(
    "my-judge",
    "这是某某自动判断后台工作流，无人值守。"
    "请按 skill Workflow 输出规定 JSON，不要中途停下询问。",
)
```

然后在 `run_headless_skill(..., context_suffix="my-judge")`，或在 `_CONTEXT_WORKFLOW_RULES` 中增加匹配规则（需改 `hermes_headless_guard.py`）。

内置 workflow key：`intel-sync`、`classify`、`summarize`、**`auto-reply`**、`default`。

### 3.3 审批策略（deny-list，非白名单）

**默认：所有 approval 类型自动 ALLOW（session）**，包括 `execute_code`、terminal、network、git、config、write 等。

**仅拒绝（DENY）**：

- `effects.kind == delete`
- 命令命中 `_DENY_RES`（`rm -rf`、`DROP TABLE`、删 `data.db` / `intel_items`、`git push --force` 等）
- `pattern_key` 为 `recursive_delete`、`drop_table` 等删除类

**不要**再逐条往白名单加工具类型；新工具默认可跑，除非属于删除/破坏性。

---

## 四、环境变量

| 变量 | 默认 | 说明 |
|------|------|------|
| `HERMES_AUTO_APPROVE` | `1` | `0/false/off` 关闭自动审批与 clarify |
| `HERMES_HEADLESS_CLARIFY_REPLY` | 空 | 非空时 **覆盖** 所有 workflow 的 clarify 自动回复 |

cron 示例见 `deploy/onboarding-intel-sync.cron`（显式 `HERMES_AUTO_APPROVE=1`）。

---

## 五、日志与验收

后台任务日志中应出现：

```
headless-guard ALLOW session (skill:onboarding-intel-sync): ...
```

破坏性操作：

```
headless-guard DENY (skill:...): rm -rf ...
```

**验收：**

```bash
# volc ECS
grep headless-guard /var/log/onboarding-intel-sync.log | tail
python3 scripts/classify_communication.py --hermes-only

# 咨询自动回复（dry-run：跑 skill + 解析 JSON，不发飞书）
cd /opt/onboarding-dashboard
COMM_AUTO_REPLY_ENABLED=1 COMM_AUTO_REPLY_DRY_RUN=1 \
  python3 scripts/test_auto_reply.py --live --dry-run
# 期望：should_auto_reply + draft（多轮 tool 需等 session 落库，勿只看 SSE 首段 token）
```

侧栏助手：发一条需审批的消息 → **应出现 WebUI 审批按钮**，不由 guard 自动点。

---

## 六、相关文档

- [`AI_ASSISTANT.md`](./AI_ASSISTANT.md) — 侧栏 vs 后台分工  
- [`INTEL.md`](./INTEL.md) — 资讯 cron 与 `HERMES_AUTO_APPROVE`  
- [`DEVELOPMENT.md`](./DEVELOPMENT.md) §四 — 模块速查  
- Hermes 集成：hermes-native `docs/project/onboarding-dashboard-integration.md`
