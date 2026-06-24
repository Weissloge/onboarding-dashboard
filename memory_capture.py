"""Fire-and-forget dashboard activity → Memory Gateway L0 (/capture).

L0 文案采用中文叙述体，便于 L1 episodic 提取（客观事件 + 完整实体属性）。
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any, Optional

logger = logging.getLogger("onboarding.memory_capture")

_ENABLED: Optional[bool] = None
_API_KEY: Optional[str] = None
_GATEWAY_URL: Optional[str] = None

_STAGE_LABELS = {
    "pending": "待处理",
    "active": "进行中",
    "done": "已完成",
    "blocked": "已阻塞",
    "abandoned": "已放弃",
}
_PRIORITY_LABELS = {
    "urgent": "紧急",
    "high": "高",
    "medium": "中",
    "low": "低",
}
_GOAL_LEVEL_LABELS = {
    "quarterly": "季度目标",
    "monthly": "月度目标",
    "short_term": "短期目标",
}
_GOAL_STATUS_LABELS = {
    "active": "进行中",
    "done": "已完成",
    "abandoned": "已放弃",
}
_DOMAIN_LABELS = {
    "work": "工作",
    "life": "生活",
    "learning": "学习",
}
_CHANNEL_LABELS = {
    "api": "工作看板网页",
    "feishu": "飞书",
    "email": "邮件",
    "feishu_task": "飞书任务同步",
    "feishu_calendar": "飞书日历同步",
    "classify": "沟通自动分类",
    "intel_sync": "资讯同步",
    "promote_intel": "沟通晋升资讯",
    "promote_kb": "资讯沉淀知识库",
}
_PURPOSE_LABELS = {
    "notify": "通知",
    "task": "任务",
    "consult": "咨询",
    "unclassified": "未分类",
    "marketing": "营销",
}
_TIER_LABELS = {
    "work": "工作资讯",
    "company": "公司资讯",
    "life": "生活资讯",
}
_READ_LABELS = {"read": "已读", "unread": "未读"}
_SOURCE_LABELS = {
    "manual": "手动创建",
    "feishu": "飞书日历",
    "feishu_task": "飞书任务",
}
_KB_SOURCE_LABELS = {
    "intel": "来自资讯",
    "manual": "手动创建",
    "output": "产出物",
    "shared": "共享文档",
    "feishu_doc": "飞书文档",
}
_KB_DOC_TYPE_LABELS = {
    "doc": "文档",
    "sheet": "表格",
    "wiki": "知识页",
    "link": "链接",
    "note": "笔记",
    "video": "视频",
    "image": "图像",
}
_KB_CATEGORY_LABELS = {
    "external": "外部文档",
    "feishu_cloud": "飞书文档",
    "feishu_wiki": "飞书知识库",
}
_DOMAIN_ENTITY_LABELS = {
    "intel": "资讯",
    "comm": "沟通消息",
    "email": "邮件",
    "kb": "知识库条目",
    "goal": "目标",
    "todo": "待办",
}


def _load_gateway_api_key() -> str:
    global _API_KEY
    if _API_KEY is not None:
        return _API_KEY
    key = (
        os.environ.get("MEMORY_GATEWAY_API_KEY")
        or os.environ.get("TDAI_GATEWAY_API_KEY")
        or ""
    ).strip()
    if not key and os.path.isfile("/etc/memory-tencentdb.env"):
        try:
            with open("/etc/memory-tencentdb.env", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("TDAI_GATEWAY_API_KEY="):
                        key = line.split("=", 1)[1].strip()
                        break
        except OSError:
            pass
    _API_KEY = key
    return key


def _gateway_url() -> str:
    global _GATEWAY_URL
    if _GATEWAY_URL is None:
        _GATEWAY_URL = (
            os.environ.get("MEMORY_GATEWAY_URL") or "http://127.0.0.1:8420"
        ).rstrip("/")
    return _GATEWAY_URL


def is_enabled() -> bool:
    global _ENABLED
    if _ENABLED is not None:
        return _ENABLED
    flag = os.environ.get("MEMORY_CAPTURE_ENABLED", "").strip().lower()
    if flag in ("0", "false", "no", "off"):
        _ENABLED = False
        return False
    if not _load_gateway_api_key():
        _ENABLED = False
        return False
    _ENABLED = True
    return True


def _session_key(domain: str, entity_id: str) -> str:
    eid = re.sub(r"[^\w\-.:@]+", "_", (entity_id or "unknown"))[:120]
    return f"onboarding:{domain}:{eid}"


def _truncate(text: str, limit: int = 5500) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _norm_link_id(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def link_fields_changed(
    prev_todo: Any = "",
    prev_goal: Any = "",
    todo_id: Any = "",
    goal_id: Any = "",
) -> bool:
    return _norm_link_id(prev_todo) != _norm_link_id(todo_id) or _norm_link_id(
        prev_goal
    ) != _norm_link_id(goal_id)


def _label(mapping: dict[str, str], value: Any, default: str = "未设置") -> str:
    key = str(value or "").strip()
    if not key:
        return default
    return mapping.get(key, key)


def _now_cn() -> str:
    return datetime.now().strftime("%Y年%m月%d日 %H:%M")


def _channel_cn(channel: str) -> str:
    return _CHANNEL_LABELS.get(channel, channel or "工作看板")


def _sentence_user(when: str, channel: str, event: str) -> str:
    ch = _channel_cn(channel)
    return f"用户于 {when} 在{ch}{event}。"


def _lines(*parts: str) -> str:
    return "\n".join(p for p in parts if p and p.strip())


def _describe_change(
    label: str,
    old: Any,
    new: Any,
    *,
    value_map: Optional[dict[str, str]] = None,
) -> str:
    omap = value_map or {}
    old_s = omap.get(str(old or "").strip(), str(old or "").strip() or "无")
    new_s = omap.get(str(new or "").strip(), str(new or "").strip() or "无")
    if old_s == new_s:
        return ""
    return f"{label}由「{old_s}」变更为「{new_s}」"


def _format_goal_detail(
    goal: Optional[dict],
    *,
    prefix: str = "目标",
    parent_goal: Optional[dict] = None,
) -> str:
    if not goal:
        return ""
    title = (goal.get("title") or "").strip() or "（无标题）"
    lines = [
        f"{prefix}标题：{title}",
        f"{prefix}层级：{_label(_GOAL_LEVEL_LABELS, goal.get('level'))}",
        f"{prefix}状态：{_label(_GOAL_STATUS_LABELS, goal.get('status'))}",
        f"说明：{(goal.get('description') or goal.get('note') or '无')[:500]}",
    ]
    if parent_goal:
        pt = (parent_goal.get("title") or "").strip() or "（无标题）"
        lines.append(
            f"上级目标：{_label(_GOAL_LEVEL_LABELS, parent_goal.get('level'))}「{pt}」"
        )
    elif goal.get("parent_goal_id"):
        lines.append("上级目标：已关联（详情未展开）")
    created = (goal.get("created_at") or "").strip()
    updated = (goal.get("updated_at") or "").strip()
    if created:
        lines.append(f"创建时间：{created}")
    if updated and updated != created:
        lines.append(f"最后更新：{updated}")
    return _lines(*lines)


def _format_intel_detail(intel: Optional[dict], *, prefix: str = "资讯") -> str:
    if not intel:
        return ""
    title = (intel.get("title") or "").strip() or "（无标题）"
    lines = [
        f"{prefix}标题：{title}",
        f"{prefix}层级：{_label(_TIER_LABELS, intel.get('tier'))}",
    ]
    summary = (intel.get("summary") or "").strip()
    body = (intel.get("body") or "").strip()
    if summary:
        lines.append(f"摘要：{summary[:500]}")
    lines.append(f"正文：{(body or summary or '无')[:2000]}")
    source = (intel.get("source_name") or "").strip()
    if source:
        lines.append(f"来源：{source}")
    url = (intel.get("source_url") or "").strip()
    if url:
        lines.append(f"链接：{url[:500]}")
    pub = (intel.get("published_at") or "").strip()
    if pub:
        lines.append(f"发布时间：{pub}")
    if intel.get("is_focus") is not None:
        lines.append(f"是否重点关注：{'是' if intel.get('is_focus') else '否'}")
    return _lines(*lines)


def _format_kb_detail(kb: Optional[dict], *, prefix: str = "知识库条目") -> str:
    if not kb:
        return ""
    title = (kb.get("title") or "").strip() or "（无标题）"
    desc = (kb.get("description") or "").strip()
    url = (kb.get("url") or "").strip()
    embed = (kb.get("embed_text") or "").strip()
    lines = [
        f"{prefix}标题：{title}",
        f"条目类型：{_KB_DOC_TYPE_LABELS.get(kb.get('doc_type') or 'link', '链接')}",
        f"来源类型：{_KB_SOURCE_LABELS.get(kb.get('source_type') or 'manual', kb.get('source_type') or '手动')}",
        f"说明：{desc[:2000] if desc else '无'}",
    ]
    if embed and embed != desc:
        lines.append(f"索引正文：{embed[:2000]}")
    if url:
        lines.append(f"链接：{url[:500]}")
    author = (kb.get("author") or "").strip()
    if author:
        lines.append(f"作者：{author}")
    tags_raw = kb.get("tags") or "[]"
    try:
        tags = json.loads(tags_raw) if isinstance(tags_raw, str) else tags_raw
        tag_s = "、".join(str(t) for t in tags if t) if tags else "无"
    except (TypeError, ValueError):
        tag_s = str(tags_raw) if tags_raw else "无"
    lines.append(f"标签：{tag_s}")
    cat = (kb.get("display_category") or "").strip()
    if cat:
        lines.append(
            f"展示分类：{_KB_CATEGORY_LABELS.get(cat, cat)}"
        )
    pub = (kb.get("published_at") or "").strip()
    if pub:
        lines.append(f"发布时间：{pub}")
    created = (kb.get("created_at") or "").strip()
    if created:
        lines.append(f"入库时间：{created}")
    return _lines(*lines)


def _format_todo_detail(
    todo: Optional[dict],
    *,
    prefix: str = "待办",
    related_goal: Optional[dict] = None,
) -> str:
    if not todo:
        return ""
    title = (todo.get("title") or "").strip() or "（无标题）"
    ddl = (todo.get("ddl") or "").strip()
    note = (todo.get("note") or "").strip()
    lines = [
        f"{prefix}标题：{title}",
        f"{prefix}阶段：{_label(_STAGE_LABELS, todo.get('stage'))}",
        f"{prefix}优先级：{_label(_PRIORITY_LABELS, todo.get('priority'))}",
        f"{prefix}领域：{_label(_DOMAIN_LABELS, todo.get('domain'))}",
        f"截止日期：{ddl or '无'}",
        f"备注：{note[:300] if note else '无'}",
        f"来源：{_label(_SOURCE_LABELS, (todo.get('source') or '').strip() or 'manual')}",
    ]
    contact = (todo.get("contact") or "").strip()
    if contact:
        lines.append(f"联系人：{contact[:120]}")
    deliverable = (todo.get("deliverable") or "").strip()
    if deliverable:
        lines.append(f"交付物：{deliverable[:300]}")
    created = (todo.get("created_at") or "").strip()
    updated = (todo.get("updated_at") or "").strip()
    if created:
        lines.append(f"创建时间：{created}")
    if updated and updated != created:
        lines.append(f"最后更新：{updated}")
    if related_goal:
        gtitle = (related_goal.get("title") or "").strip() or "（无标题）"
        lines.append(
            f"关联目标：{_label(_GOAL_LEVEL_LABELS, related_goal.get('level'))}"
            f"「{gtitle}」"
        )
    elif todo.get("goal_id"):
        lines.append("关联目标：已关联（详情未展开）")
    return _lines(*lines)


def _format_comm_messages(messages: Optional[list[dict]]) -> str:
    if not messages:
        return ""
    blocks: list[str] = []
    for i, m in enumerate(messages, 1):
        sender = (m.get("sender_name") or m.get("sender_id") or "未知发送人").strip()
        when = (m.get("received_at") or "").strip()
        text = (m.get("body") or m.get("title") or "").strip() or "（无正文）"
        head = f"第{i}条"
        if when:
            head += f"（{when}）"
        blocks.append(f"{head}，{sender}：{text[:2000]}")
    return "对话内容：\n" + "\n".join(blocks)


def _format_comm_reply_detail(
    *,
    reply_body: str = "",
    auto_draft: str = "",
    is_auto: bool = False,
) -> str:
    text = (reply_body or auto_draft or "").strip()
    if not text:
        return ""
    label = "自动回复" if is_auto else "我的回复"
    return f"{label}：{text[:2000]}"


def _format_comm_detail(comm: Optional[dict]) -> str:
    if not comm:
        return ""
    sender = (comm.get("sender_name") or comm.get("sender_id") or "未知发送人").strip()
    parts = [
        f"发件人：{sender}",
    ]
    chat = (comm.get("chat_name") or "").strip()
    if chat:
        parts.append(f"会话：{chat}")
    conv = (comm.get("conv_type") or "").strip()
    if conv:
        conv_labels = {
            "group": "群聊",
            "p2p": "私聊",
            "high_priority_p2p": "高优先级私聊",
        }
        parts.append(f"会话类型：{conv_labels.get(conv, conv)}")
    title = (comm.get("title") or "").strip()
    body = (comm.get("body") or "").strip()
    incoming = body or title or "（无正文）"
    if title and title != body:
        parts.append(f"消息标题：{title[:200]}")
    parts.append(f"收到消息：{incoming[:2000]}")
    received = (comm.get("received_at") or "").strip()
    if received:
        parts.append(f"接收时间：{received}")
    reply_line = _format_comm_reply_detail(
        reply_body=str(comm.get("reply_body") or ""),
        auto_draft=str(comm.get("auto_reply_draft") or ""),
        is_auto=bool(comm.get("reply_is_auto")),
    )
    if reply_line:
        parts.append(reply_line)
    return _lines(*parts)


def capture_goal_event(
    *,
    action: str,
    goal_id: str,
    row: dict,
    prev: Optional[dict] = None,
    channel: str = "api",
    changed_fields: Optional[list[str]] = None,
    child_goal_ids: Optional[list[str]] = None,
    parent_goal: Optional[dict] = None,
) -> None:
    title = (row.get("title") or "").strip() or goal_id
    when = _now_cn()
    verb = {"create": "新建了", "update": "更新了", "delete": "删除了"}.get(
        action, "操作了"
    )
    user = _sentence_user(
        when,
        channel,
        f"{verb}目标「{title}」（{_label(_GOAL_LEVEL_LABELS, row.get('level'))}）",
    )
    parts = [_format_goal_detail(row, parent_goal=parent_goal)]
    if prev and changed_fields:
        changes: list[str] = []
        field_labels = {
            "title": "标题",
            "level": "层级",
            "status": "状态",
            "parent_goal_id": "上级目标",
            "description": "说明",
        }
        value_maps = {
            "level": _GOAL_LEVEL_LABELS,
            "status": _GOAL_STATUS_LABELS,
        }
        for field in changed_fields:
            if field == "child_goal_ids":
                continue
            if field in prev and prev.get(field) != row.get(field):
                ch = _describe_change(
                    field_labels.get(field, field),
                    prev.get(field),
                    row.get(field),
                    value_map=value_maps.get(field),
                )
                if ch:
                    changes.append(ch)
        if changes:
            parts.append("本次变更：" + "；".join(changes))
    if child_goal_ids:
        parts.append(f"挂载子目标数量：{len(child_goal_ids)} 个")
    capture_activity(
        domain="goal",
        action=action,
        entity_id=goal_id,
        user_content=user,
        assistant_content=_lines(*parts),
    )


def capture_todo_event(
    *,
    action: str,
    todo_id: str,
    row: dict,
    prev: Optional[dict] = None,
    channel: str = "api",
    changed_fields: Optional[list[str]] = None,
    related_goal: Optional[dict] = None,
) -> None:
    title = (row.get("title") or "").strip() or todo_id
    when = _now_cn()
    stage_cn = _label(_STAGE_LABELS, row.get("stage"))
    if action == "create":
        event = f"新建了待办「{title}」（当前阶段：{stage_cn}）"
    elif action == "delete":
        event = f"删除了待办「{title}」"
    elif row.get("stage") == "done" and (not prev or prev.get("stage") != "done"):
        event = f"将待办「{title}」标记为已完成"
    else:
        event = f"更新了待办「{title}」"
    user = _sentence_user(when, channel, event)
    parts = [_format_todo_detail(row, related_goal=related_goal)]
    if prev and changed_fields:
        changes: list[str] = []
        maps = {
            "stage": _STAGE_LABELS,
            "priority": _PRIORITY_LABELS,
            "domain": _DOMAIN_LABELS,
        }
        labels = {
            "title": "标题",
            "stage": "阶段",
            "priority": "优先级",
            "domain": "领域",
            "ddl": "截止日期",
            "note": "备注",
            "goal_id": "关联目标",
        }
        for field in changed_fields:
            if field in prev and prev.get(field) != row.get(field):
                if field == "goal_id" and related_goal:
                    old_g = prev.get("goal_id") or "无"
                    new_g = row.get("goal_id") or "无"
                    if old_g != new_g:
                        gtitle = (related_goal.get("title") or "").strip()
                        if new_g and new_g != "无":
                            changes.append(
                                f"关联目标变更为「{gtitle}」"
                                f"（{_label(_GOAL_LEVEL_LABELS, related_goal.get('level'))}）"
                            )
                        else:
                            changes.append("关联目标已解除")
                else:
                    ch = _describe_change(
                        labels.get(field, field),
                        prev.get(field),
                        row.get(field),
                        value_map=maps.get(field),
                    )
                    if ch:
                        changes.append(ch)
        if changes:
            parts.append("本次变更：" + "；".join(changes))
    capture_activity(
        domain="todo",
        action=action,
        entity_id=todo_id,
        user_content=user,
        assistant_content=_lines(*parts),
    )


def capture_entity_link(
    *,
    domain: str,
    entity_id: str,
    entity_label: str,
    todo_id: Any = "",
    goal_id: Any = "",
    prev_todo: Any = "",
    prev_goal: Any = "",
    channel: str = "api",
    related_todo: Optional[dict] = None,
    related_goal: Optional[dict] = None,
    extra: Optional[dict] = None,
) -> None:
    if not link_fields_changed(prev_todo, prev_goal, todo_id, goal_id):
        return
    label = _DOMAIN_ENTITY_LABELS.get(domain, domain)
    title = (entity_label or "").strip() or entity_id
    when = _now_cn()
    user = _sentence_user(
        when,
        channel,
        f"将{label}「{title}」与待办或目标建立了关联",
    )
    parts: list[str] = [f"关联对象：{label}「{title}」"]
    nt, ng = _norm_link_id(todo_id), _norm_link_id(goal_id)
    pt, pg = _norm_link_id(prev_todo), _norm_link_id(prev_goal)
    if nt:
        if related_todo:
            parts.append("关联待办：\n" + _format_todo_detail(related_todo, related_goal=related_goal))
        else:
            parts.append(f"关联待办标识：{nt}")
    elif pt and not nt:
        parts.append("关联待办：已解除")
    if ng and not nt:
        if related_goal:
            parts.append("关联目标：\n" + _format_goal_detail(related_goal))
        else:
            parts.append(f"关联目标标识：{ng}")
    elif pg and not ng:
        parts.append("关联目标：已解除")
    if extra:
        extra_lines = []
        if extra.get("purpose"):
            extra_lines.append(
                f"沟通目的：{_label(_PURPOSE_LABELS, extra.get('purpose'))}"
            )
        if extra.get("link_confidence"):
            conf = extra.get("link_confidence")
            conf_map = {"high": "高", "medium": "中", "low": "低", "none": "无"}
            extra_lines.append(f"关联置信度：{conf_map.get(conf, conf)}")
        if extra_lines:
            parts.append(_lines(*extra_lines))
    capture_activity(
        domain=domain,
        action="link",
        entity_id=entity_id,
        user_content=user,
        assistant_content=_lines(*parts),
    )


def capture_intel_read(
    *,
    item_id: str,
    title: str,
    prev_status: str,
    new_status: str,
    tier: str = "",
    intel_row: Optional[dict] = None,
) -> None:
    when = _now_cn()
    verb = "标为已读" if new_status == "read" else "标为未读"
    user = _sentence_user(
        when,
        "api",
        f"将资讯「{title}」{verb}",
    )
    row = intel_row or {"title": title, "tier": tier}
    assistant = _lines(
        _format_intel_detail(row),
        f"阅读状态：{_describe_change('阅读状态', prev_status, new_status, value_map=_READ_LABELS)}",
    )
    capture_activity(
        domain="intel",
        action="read" if new_status == "read" else "unread",
        entity_id=item_id,
        user_content=user,
        assistant_content=assistant,
    )


def capture_intel_sync_batch(
    *,
    batch_id: str,
    total: int,
    created: int,
    updated: int,
    rejected: int,
    sample_titles: list[str],
    sample_items: Optional[list[dict]] = None,
) -> None:
    when = _now_cn()
    user = _sentence_user(
        when,
        "intel_sync",
        f"完成了一批资讯同步，共处理 {total} 条",
    )
    parts = [
        f"新增 {created} 条，更新 {updated} 条，拒绝 {rejected} 条。",
    ]
    if sample_items:
        for i, it in enumerate(sample_items[:5], 1):
            if isinstance(it, dict):
                parts.append(f"样例{i}：\n" + _format_intel_detail(it))
    else:
        samples = "、".join(sample_titles[:5]) if sample_titles else "无"
        parts.append(f"样例标题：{samples}")
    assistant = _lines(*parts)
    capture_activity(
        domain="intel",
        action="sync",
        entity_id=batch_id,
        user_content=user,
        assistant_content=assistant,
    )


def capture_intel_promote_from_comm(
    *,
    comm_row: dict,
    intel_row: dict,
    related_todo: Optional[dict] = None,
    related_goal: Optional[dict] = None,
) -> None:
    when = _now_cn()
    channel = comm_row.get("channel") or "feishu"
    ch = _label(_CHANNEL_LABELS, channel) if channel in _CHANNEL_LABELS else channel
    label = (
        comm_row.get("chat_name")
        or comm_row.get("sender_name")
        or "未知会话"
    )
    user = _sentence_user(
        when,
        "promote_intel",
        f"将{ch}消息「{label}」沉淀入库为资讯",
    )
    parts = [
        "原始消息：",
        _format_comm_detail(comm_row),
        "入库资讯：",
        _format_intel_detail(intel_row),
    ]
    if related_todo:
        parts.append("关联待办：\n" + _format_todo_detail(related_todo, related_goal=related_goal))
    elif related_goal:
        parts.append("关联目标：\n" + _format_goal_detail(related_goal))
    capture_activity(
        domain="intel",
        action="promote_from_comm",
        entity_id=intel_row.get("id") or comm_row.get("id") or "unknown",
        user_content=user,
        assistant_content=_lines(*parts),
    )


def capture_comm_update(
    *,
    comm_id: str,
    chat_label: str,
    channel: str,
    audit_status: str = "",
    reply_status: str = "",
    is_auto: bool = False,
    read_status: str = "",
    changed: Optional[list[str]] = None,
    comm_row: Optional[dict] = None,
) -> None:
    when = _now_cn()
    ch = _label(_CHANNEL_LABELS, channel) if channel in _CHANNEL_LABELS else channel
    user = _sentence_user(
        when,
        "api",
        f"更新了{ch}消息「{chat_label}」的处理状态",
    )
    reply_map = {"replied": "已回复", "unreplied": "未回复"}
    audit_map = {"pending": "待审计", "approved": "已通过", "rejected": "已驳回", "sent": "已发送"}
    parts = [
        f"会话对象：{chat_label}",
        f"回复状态：{reply_map.get(reply_status, reply_status or '未知')}",
        f"是否自动回复：{'是' if is_auto else '否'}",
        f"阅读状态：{_label(_READ_LABELS, read_status)}",
    ]
    detail = _format_comm_detail(comm_row)
    if detail:
        parts.append(detail)
    if audit_status:
        parts.append(f"审计状态：{audit_map.get(audit_status, audit_status)}")
    if changed:
        field_labels = {
            "audit_status": "审计状态",
            "reply_status": "回复状态",
            "read_status": "阅读状态",
            "auto_reply_draft": "自动回复草稿",
            "reply_body": "回复正文",
            "todo_id": "关联待办",
            "goal_id": "关联目标",
        }
        changed_cn = [field_labels.get(f, f) for f in changed]
        parts.append(f"修改字段：{'、'.join(changed_cn)}")
    capture_activity(
        domain="comm",
        action="audit" if audit_status else "comm_update",
        entity_id=comm_id,
        user_content=user,
        assistant_content=_lines(*parts),
    )


def capture_auto_reply(
    *,
    round_id: str,
    chat_label: str,
    sent: bool,
    draft: str = "",
    confidence: Any = None,
    skipped: bool = False,
    skip_reason: str = "",
    incoming_messages: Optional[list[dict]] = None,
) -> None:
    when = _now_cn()
    if skipped:
        user = _sentence_user(
            when,
            "api",
            f"对飞书会话「{chat_label}」的咨询消息评估后未执行自动回复",
        )
        parts = []
        msg_block = _format_comm_messages(incoming_messages)
        if msg_block:
            parts.append(msg_block)
        parts.append(f"跳过原因：{skip_reason or '不符合自动回复条件'}")
        assistant = _lines(*parts)
        action = "auto_reply_skip"
    else:
        user = _sentence_user(
            when,
            "api",
            f"对飞书会话「{chat_label}」的咨询消息触发了自动回复"
            f"并已{'成功发送' if sent else '尝试发送（未成功）'}",
        )
        conf = f"{confidence}" if confidence is not None else "未知"
        parts = []
        msg_block = _format_comm_messages(incoming_messages)
        if msg_block:
            parts.append(msg_block)
        reply_line = _format_comm_reply_detail(reply_body="", auto_draft=draft, is_auto=True)
        if reply_line:
            parts.append(reply_line)
        parts.extend([
            f"发送结果：{'已成功发送' if sent else '发送失败'}",
            f"模型置信度：{conf}",
            "审计状态：待人工审计",
        ])
        assistant = _lines(*parts)
        action = "auto_reply"
    capture_activity(
        domain="comm",
        action=action,
        entity_id=round_id,
        user_content=user,
        assistant_content=assistant,
    )


def capture_classify_round(
    *,
    round_id: str,
    chat_label: str,
    msg_count: int,
    purpose: str,
    is_high_priority: bool,
    todo_id: Optional[str],
    goal_id: Optional[str],
    link_confidence: str,
    reason: str,
    related_todo: Optional[dict] = None,
    related_goal: Optional[dict] = None,
    messages: Optional[list[dict]] = None,
) -> None:
    when = _now_cn()
    user = _sentence_user(
        when,
        "classify",
        f"完成了一轮飞书沟通的智能分类（会话「{chat_label}」，共 {msg_count} 条消息）",
    )
    conf_map = {"high": "高", "medium": "中", "low": "低", "none": "无"}
    parts = [
        f"沟通目的：{_label(_PURPOSE_LABELS, purpose)}",
        f"是否高优先级：{'是' if is_high_priority else '否'}",
        f"分类说明：{(reason or '')[:200]}",
        f"关联置信度：{conf_map.get(link_confidence, link_confidence)}",
    ]
    msg_block = _format_comm_messages(messages)
    if msg_block:
        parts.append(msg_block)
    if todo_id and related_todo:
        parts.append("关联待办：\n" + _format_todo_detail(related_todo, related_goal=related_goal))
    elif goal_id and related_goal:
        parts.append("关联目标：\n" + _format_goal_detail(related_goal))
    else:
        parts.append("关联待办或目标：无")
    capture_activity(
        domain="comm",
        action="classify",
        entity_id=round_id,
        user_content=user,
        assistant_content=_lines(*parts),
    )
    if todo_id or goal_id:
        capture_entity_link(
            domain="comm",
            entity_id=round_id,
            entity_label=chat_label,
            todo_id=todo_id,
            goal_id=goal_id,
            channel="classify",
            related_todo=related_todo,
            related_goal=related_goal,
            extra={"purpose": purpose, "link_confidence": link_confidence},
        )


def capture_email_enrich(
    *,
    entity_id: str,
    subject: str,
    sender_name: str,
    sender_email: str,
    purpose: str,
    summary: str,
    classifier: str,
    body: str = "",
) -> None:
    when = _now_cn()
    sender = sender_name or sender_email or "未知发件人"
    user = _sentence_user(
        when,
        "email",
        f"收到来自「{sender}」的邮件「{subject[:80]}」，系统已完成摘要与分类",
    )
    src = "智能模型" if classifier == "hermes" else "规则引擎"
    assistant = _lines(
        f"邮件主题：{subject[:200]}",
        f"发件人：{sender}（{sender_email or '地址未知'}）",
        f"邮件正文：{(body or '（无正文）')[:2000]}",
        f"沟通目的：{_label(_PURPOSE_LABELS, purpose)}",
        f"摘要：{summary[:300]}",
        f"分类来源：{src}",
    )
    capture_activity(
        domain="email",
        action="enrich",
        entity_id=entity_id,
        user_content=user,
        assistant_content=assistant,
    )


def capture_kb_promote(
    *,
    intel_id: str,
    destination: str,
    intel_row: Optional[dict] = None,
    kb_row: Optional[dict] = None,
    created: bool = True,
    intel_removed: bool = False,
    display_category_label: str = "",
    feishu_export: Optional[dict] = None,
    related_todo: Optional[dict] = None,
    related_goal: Optional[dict] = None,
) -> None:
    intel_title = (
        (intel_row or {}).get("title") or intel_id
    ).strip() or intel_id
    when = _now_cn()
    dest = "飞书云文档" if destination == "feishu_doc" else "本地知识库"
    user = _sentence_user(
        when,
        "promote_kb",
        f"将资讯「{intel_title}」沉淀至{dest}",
    )
    parts = [
        f"沉淀去向：{dest}",
        f"操作结果：{'新建' if created else '使用已有'}知识库条目"
        f"{'，原资讯已从资讯库移除' if intel_removed else ''}",
    ]
    if display_category_label:
        parts.append(f"知识库分类：{display_category_label}")
    if feishu_export:
        if feishu_export.get("url"):
            parts.append(f"飞书文档链接：{feishu_export['url'][:500]}")
        if feishu_export.get("message"):
            parts.append(f"飞书导出说明：{feishu_export['message'][:200]}")
        if feishu_export.get("skipped"):
            parts.append("飞书导出：已存在，未重复创建")
    if intel_row:
        parts.append("来源资讯：\n" + _format_intel_detail(intel_row))
    if kb_row:
        parts.append("生成知识库条目：\n" + _format_kb_detail(kb_row))
    if related_todo:
        parts.append("关联待办：\n" + _format_todo_detail(related_todo, related_goal=related_goal))
    elif related_goal:
        parts.append("关联目标：\n" + _format_goal_detail(related_goal))
    capture_activity(
        domain="kb",
        action="promote",
        entity_id=kb_row.get("id") if kb_row else intel_id,
        user_content=user,
        assistant_content=_lines(*parts),
    )


def capture_activity(
    *,
    domain: str,
    action: str,
    entity_id: str,
    user_content: str,
    assistant_content: str,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    """Queue one user+assistant turn for Memory Gateway L0."""
    if not is_enabled():
        return
    user_line = _truncate(user_content)
    assist_line = _truncate(assistant_content or "（无补充记录）")
    payload = {
        "session_key": _session_key(domain, entity_id),
        "user_content": user_line,
        "assistant_content": assist_line,
    }
    threading.Thread(
        target=_post_capture,
        args=(payload, metadata),
        daemon=True,
        name=f"memory-capture-{domain}",
    ).start()


def capture_from_envelope(envelope: dict) -> None:
    capture_activity(
        domain=str(envelope.get("domain") or "activity"),
        action=str(envelope.get("action") or "event"),
        entity_id=str(
            envelope.get("entity_id") or envelope.get("session_key") or "unknown"
        ),
        user_content=str(envelope.get("user_content") or ""),
        assistant_content=str(envelope.get("assistant_content") or ""),
        metadata=envelope.get("metadata")
        if isinstance(envelope.get("metadata"), dict)
        else None,
    )


def _post_capture(payload: dict, metadata: Optional[dict] = None) -> None:
    api_key = _load_gateway_api_key()
    if not api_key:
        return
    url = f"{_gateway_url()}/capture"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status >= 300:
                logger.warning(
                    "memory capture HTTP %s key=%s meta=%s",
                    resp.status,
                    payload.get("session_key"),
                    metadata,
                )
    except urllib.error.HTTPError as e:
        logger.warning(
            "memory capture failed HTTP %s key=%s: %s",
            e.code,
            payload.get("session_key"),
            e,
        )
    except Exception as e:
        logger.warning(
            "memory capture failed key=%s: %s",
            payload.get("session_key"),
            e,
        )
