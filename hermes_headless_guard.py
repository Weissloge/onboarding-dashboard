"""看板后台 Hermes Agent 守护服务 — 自动审批 + clarify 自动回复。

**适用**：cron、invoke_skill、看板 Python 自动起的临时会话（`onboarding:*@`）
**不适用**：AI 工作助手侧栏（用户手动点审批；见 assistant_service）

策略：**除删除/破坏性操作外，所有审批类型一律自动 ALLOW（session）**；
clarify 一律自动回复。不逐条白名单工具类型。
"""
from __future__ import annotations

import logging
import os
import re
import time
from typing import Any, Callable, Optional

logger = logging.getLogger("onboarding.hermes.headless_guard")

# 硬拒绝：删库、rm -rf、force push、写 production data.db 等
_DENY_RES = re.compile(
    r"(?i)"
    r"(\brm\s+-rf\b|\brm\s+-r\b|\bunlink\s*\(|"
    r"\bDROP\s+TABLE\b|\bTRUNCATE\b|\bDELETE\s+FROM\b.*\bintel_items\b|"
    r"\bdata\.db\b|\bsqlite3\b.*\bDELETE\b|"
    r"\bformat\s+[a-z]:|\bmkfs\b|\bdd\s+if=|"
    r"\bgit\s+push\s+--force\b|\bgit\s+reset\s+--hard\b|"
    r">\s*/etc/|>\s*/opt/onboarding-dashboard/data\.db|"
    r"\bchmod\s+-R\s+777\b|\bchown\s+-R\b.*/opt/onboarding-dashboard)"
)

_DENY_PATTERN_KEYS = frozenset(
    {
        "delete",
        "destructive",
        "recursive_delete",
        "drop_table",
        "truncate",
        "database_delete",
        "irreversible_delete",
    }
)

# Hermes workspace 内 kb-summarize 等任务偶发的临时 JSON，允许 rm/rm -f 单文件清理
_WORKSPACE_EPHEMERAL_RE = re.compile(
    r"(?i)(?:/home/hermes/workspace|hermes/workspace).*"
    r"(?:kb[-_.]?summarize|kb_output|onboarding-kb-result|_tmp_kb|\.temp-kb|\.kb-summarize)"
)

# onboarding-intel-sync 约定临时文件：/tmp/onboarding-intel-{token}.json（单文件，无通配符）
# 见 skills/onboarding/intel-sync/references/temp-files.md
_INTEL_EPHEMERAL_FILE_RE = re.compile(
    r"(?i)^/tmp/onboarding-intel-[a-z0-9-]{4,64}\.json$"
)


def _rm_command_paths(blob: str) -> list[str]:
    """Extract path arguments from a simple rm/rm -f command."""
    m = re.search(r"(?i)\brm\s+(?:-(?:[a-zA-Z]+(?:\s+|$))+)?(.+)$", blob.strip())
    if not m:
        return []
    return [p for p in re.split(r"\s+", m.group(1).strip()) if p and not p.startswith("-")]


def _is_intel_ephemeral_delete(blob: str, target: str = "") -> bool:
    """Allow rm -f only for explicit /tmp/onboarding-intel-{token}.json (no globs)."""
    combined = f"{blob} {target}".strip()
    if not combined or _DENY_RES.search(combined):
        return False
    if re.search(r"[\*\?]", combined):
        return False
    paths = _rm_command_paths(combined)
    if not paths:
        return False
    return all(_INTEL_EPHEMERAL_FILE_RE.match(p) for p in paths)


def _is_safe_ephemeral_delete(blob: str, target: str = "") -> bool:
    """Allow single-file rm in Hermes workspace temps; still deny rm -rf / data.db."""
    combined = f"{blob} {target}".strip()
    if not combined or _DENY_RES.search(combined):
        return False
    if _is_intel_ephemeral_delete(combined):
        return True
    if _WORKSPACE_EPHEMERAL_RE.search(combined):
        return True
    return bool(
        re.search(
            r"(?i)\brm\s+(-f\s+)?(?:/home/hermes/workspace|~/workspace)/[\w./-]+\.(?:json|tmp)\b",
            combined,
        )
    )


# workflow_key → clarify 自动回复（可 register_workflow_clarify 扩展）
WORKFLOW_CLARIFY_TEMPLATES: dict[str, str] = {
    "intel-sync": (
        "这是资讯同步后台工作流，无人值守。"
        "请按 onboarding-intel-sync skill 的 Workflow 执行到底："
        "完成扫源、中文策展、intel-api.sh batch 写库，并输出最终一行 JSON 摘要。"
        "items 的 body 必须是字符串（bullet 用换行连接，勿用 JSON 数组）。"
        "若需临时 JSON 仅可用 /tmp/onboarding-intel-{token}.json（单文件、勿通配符）；"
        "收尾仅可 rm -f 该单文件。优先直接在回复输出 JSON，不必写临时文件。"
        "可自主选用合理默认值，不必等待人工确认。"
    ),
    "classify": (
        "这是沟通/邮件自动分类后台工作流，无人值守。"
        "请按当前 skill 的目标完成判断并输出规定 JSON 结果，"
        "不要中途停下询问。"
    ),
    "summarize": (
        "这是后台摘要工作流，无人值守。"
        "请按当前 skill 的目标完成处理并**直接在回复中输出一行 JSON**，"
        "不要写临时文件、不要 shell/rm/execute_code，不要中途停下询问。"
    ),
    "auto-reply": (
        "这是咨询类自动回复后台工作流，无人值守。"
        "请按 onboarding-communication-auto-reply 的 Workflow 执行："
        "门禁 → agent-api.sh 检索知识库/关联资料 → 输出一行 JSON（含 draft）。"
        "可自主完成检索与成稿，不要中途停下询问。"
    ),
    "default": (
        "这是无人值守的后台工作流。"
        "请按当前 skill 的目标与步骤自主执行到底，交付完整、可验收的结果；"
        "无需等待人工回复。"
    ),
}

_CONTEXT_WORKFLOW_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"intel-sync|intel_sync", re.I), "intel-sync"),
    (re.compile(r"communication-auto-reply|auto-reply|auto_reply", re.I), "auto-reply"),
    (re.compile(r"communication-purpose|classify|email", re.I), "classify"),
    (re.compile(r"summarize|kb-summarize|intel-summarize", re.I), "summarize"),
]


def register_workflow_clarify(workflow_key: str, template: str) -> None:
    WORKFLOW_CLARIFY_TEMPLATES[workflow_key.strip()] = template.strip()


def guard_enabled() -> bool:
    return os.environ.get("HERMES_AUTO_APPROVE", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def is_headless_context(context: str) -> bool:
    ctx = (context or "").strip()
    if not ctx:
        return True
    if ctx.startswith("skill:") or ctx.startswith("headless:"):
        return True
    if ctx in ("AI工作助手", "assistant", "interactive"):
        return False
    return True


def _approval_blob(data: dict[str, Any]) -> str:
    return " ".join(
        str(data.get(k) or "")
        for k in (
            "command",
            "description",
            "intent_summary",
            "operation_purpose",
            "pattern_key",
            "pattern_keys",
            "tool_name",
            "tool",
        )
    )


def is_destructive_approval(data: dict[str, Any]) -> bool:
    """True → 拒绝自动审批。仅拦截删除/破坏性；其余类型（execute_code、terminal、network…）均放行。"""
    if not isinstance(data, dict):
        return True

    blob = _approval_blob(data)
    if _DENY_RES.search(blob):
        return True
    if _is_safe_ephemeral_delete(blob):
        return False

    for eff in data.get("effects") or []:
        if not isinstance(eff, dict):
            continue
        kind = str(eff.get("kind") or "").lower()
        target = str(eff.get("target") or "")
        if kind == "delete":
            if _is_safe_ephemeral_delete(blob, target):
                continue
            return True
        if kind in ("write", "exec", "delete") and _DENY_RES.search(target):
            return True
        if kind == "delete" and any(
            x in target.lower() for x in ("data.db", "intel_items", "/opt/onboarding-dashboard")
        ):
            return True

    patterns = data.get("pattern_keys") or data.get("pattern_key") or []
    if isinstance(patterns, str):
        patterns = [patterns]
    for p in patterns:
        ps = str(p).strip().lower()
        if not ps:
            continue
        if ps in _DENY_PATTERN_KEYS:
            return True
        if any(x in ps for x in ("recursive_delete", "drop_table", "truncate", "database_delete")):
            return True

    # risk=irreversible  alone 不拒；仅当命令/效应已命中删除类时才拒（见上）
    return False


def resolve_workflow_key(context: str) -> str:
    ctx = context or ""
    for pattern, key in _CONTEXT_WORKFLOW_RULES:
        if pattern.search(ctx):
            return key
    return "default"


def clarify_reply(context: str, data: Optional[dict[str, Any]] = None) -> Optional[str]:
    if not guard_enabled():
        return None
    if data and is_destructive_approval(data):
        return None
    override = os.environ.get("HERMES_HEADLESS_CLARIFY_REPLY", "").strip()
    if override:
        return override
    key = resolve_workflow_key(context)
    return WORKFLOW_CLARIFY_TEMPLATES.get(key) or WORKFLOW_CLARIFY_TEMPLATES["default"]


def approval_choice(data: dict[str, Any], *, context: str = "") -> Optional[str]:
    """非破坏性 → session；破坏性 → deny。"""
    if not guard_enabled() or not is_headless_context(context):
        return None
    if is_destructive_approval(data):
        cmd = (data.get("command") or data.get("description") or "")[:120]
        logger.warning("headless-guard DENY (%s): %s", context, cmd)
        return "deny"
    logger.info(
        "headless-guard ALLOW session (%s): %s",
        context,
        (data.get("command") or data.get("description") or data.get("pattern_key") or "")[:80],
    )
    return "session"


def drain_pending_interactions(
    session_id: str,
    *,
    context: str,
    respond_approval: Callable[..., Any],
    respond_clarify: Callable[..., Any],
    fetch_approval_pending: Callable[[str], dict[str, Any]],
    fetch_clarify_pending: Callable[[str], dict[str, Any]],
    max_rounds: int = 24,
) -> int:
    """轮询 Hermes pending 队列，补响应 SSE 漏掉的 approval/clarify（防 BLOCKED 超时）。"""
    if not guard_enabled() or not is_headless_context(context) or not session_id:
        return 0
    handled = 0
    for _ in range(max_rounds):
        acted = False

        app = fetch_approval_pending(session_id)
        while (app.get("pending_count") or 0) > 0 and app.get("pending"):
            payload = app["pending"]
            if not isinstance(payload, dict):
                break
            choice = approval_choice(payload, context=context)
            if not choice:
                break
            respond_approval(
                session_id,
                choice,
                approval_id=str(payload.get("approval_id") or ""),
            )
            handled += 1
            acted = True
            time.sleep(0.15)
            app = fetch_approval_pending(session_id)

        clar = fetch_clarify_pending(session_id)
        pending_clar = clar.get("pending") if isinstance(clar, dict) else None
        if pending_clar:
            ans = clarify_reply(context, pending_clar if isinstance(pending_clar, dict) else None)
            if ans:
                respond_clarify(session_id, ans)
                handled += 1
                acted = True

        if not acted:
            break
        time.sleep(0.2)
    if handled:
        logger.info("headless-guard drained %s pending interactions (%s)", handled, context)
    return handled


def handle_sse_event(
    event: str,
    data: dict[str, Any],
    *,
    session_id: str,
    context: str,
    respond_approval: Callable[..., Any],
    respond_clarify: Callable[..., Any],
) -> bool:
    if not guard_enabled() or not is_headless_context(context):
        return False

    if event == "approval":
        choice = approval_choice(data, context=context)
        if not choice:
            return False
        respond_approval(
            session_id,
            choice,
            approval_id=str(data.get("approval_id") or ""),
        )
        return True

    if event == "clarify":
        ans = clarify_reply(context, data)
        if not ans:
            return False
        respond_clarify(session_id, ans)
        return True

    return False


auto_approve_enabled = guard_enabled


def clarify_response(data: dict[str, Any], *, context: str = "") -> Optional[str]:
    return clarify_reply(context, data)
