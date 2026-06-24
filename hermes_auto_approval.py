"""向后兼容 — 请改用 hermes_headless_guard（看板后台 Agent 守护服务）。"""
from __future__ import annotations

from hermes_headless_guard import (  # noqa: F401
    approval_choice,
    auto_approve_enabled,
    clarify_reply,
    clarify_response,
    guard_enabled,
    is_destructive_approval,
    register_workflow_clarify,
)
