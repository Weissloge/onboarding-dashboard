#!/usr/bin/env python3
"""Simulate all memory capture埋点 and print user/assistant text for review."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import memory_capture as mc  # noqa: E402

CAPTURED: list[dict] = []

# Force enable without real gateway
mc._ENABLED = True
mc._API_KEY = "test-key"


def _mock_capture(**kwargs):
    CAPTURED.append(kwargs)


mc.capture_activity = _mock_capture  # type: ignore[assignment]

SAMPLE_GOAL = {
    "id": "g-monthly-001",
    "title": "Q2 产品交付北极星",
    "level": "monthly",
    "status": "active",
    "description": "对齐季度 OKR，确保核心功能按时上线",
}
SAMPLE_GOAL_PREV = {
    **SAMPLE_GOAL,
    "status": "active",
    "title": "Q2 产品交付",
}
SAMPLE_TODO = {
    "id": "t-042",
    "title": "与+1 对齐本周优先级",
    "stage": "active",
    "priority": "high",
    "domain": "work",
    "ddl": "2026-06-25",
    "note": "会前准备一页纸摘要",
    "goal_id": "g-monthly-001",
    "source": "manual",
    "contact": "张经理",
    "deliverable": "一页纸优先级清单",
    "created_at": "2026-06-20T09:00:00",
    "updated_at": "2026-06-22T14:30:00",
}
SAMPLE_TODO_PREV = {
    **SAMPLE_TODO,
    "stage": "pending",
    "priority": "medium",
}
SAMPLE_INTEL = {
    "id": "intel-88",
    "title": "竞品发布新功能快讯",
    "tier": "work",
    "summary": "某竞品上线 AI 助手功能，面向企业客户。",
    "body": "据官方博客，新功能支持多轮对话与企业知识库接入，预计下月 GA。",
    "source_name": "竞品官方博客",
    "source_url": "https://example.com/competitor-launch",
    "published_at": "2026-06-20",
    "todo_id": "t-042",
    "goal_id": "g-monthly-001",
}
SAMPLE_KB = {
    "id": "kb-001",
    "title": "竞品功能跟踪-2026Q2",
    "description": "某竞品上线 AI 助手功能，面向企业客户。",
    "url": "https://example.com/competitor-launch",
    "source_type": "intel",
    "doc_type": "link",
    "tags": '["工作资讯", "竞品官方博客"]',
    "display_category": "external",
    "published_at": "2026-06-20",
    "created_at": "2026-06-23T10:00:00",
}
SAMPLE_MESSAGES = [
    {
        "sender_name": "张三",
        "body": "你好，请问 Q2 核心功能的交付时间是哪天？我们客户那边在催了。",
        "received_at": "2026-06-22T10:15:00",
    },
    {
        "sender_name": "张三",
        "body": "如果下周三前能给个明确方案就更好了。",
        "received_at": "2026-06-22T10:16:00",
    },
]
SAMPLE_COMM_ROW = {
    "sender_name": "李四",
    "chat_name": "李四",
    "title": "关于评审材料",
    "body": "评审材料里第三项风险描述不太清楚，能否帮忙补充一下？",
    "received_at": "2026-06-22T15:00:00",
    "reply_body": "好的，我已补充第三项风险说明，请查收附件。",
    "reply_is_auto": 0,
    "reply_status": "replied",
}


def run(name: str, fn):
    before = len(CAPTURED)
    fn()
    new = CAPTURED[before:]
    print(f"\n{'='*60}\n【{name}】 共 {len(new)} 条 capture\n{'='*60}")
    for i, item in enumerate(new, 1):
        print(f"\n--- 第 {i} 条 | domain={item['domain']} action={item['action']} ---")
        print("【用户侧】")
        print(item["user_content"])
        print("【助手侧】")
        print(item["assistant_content"])


def main():
    run("目标-新建", lambda: mc.capture_goal_event(
        action="create", goal_id="g-monthly-001", row=SAMPLE_GOAL, channel="api"
    ))
    run("目标-更新", lambda: mc.capture_goal_event(
        action="update",
        goal_id="g-monthly-001",
        row={**SAMPLE_GOAL, "title": "Q2 产品交付北极星", "status": "done"},
        prev=SAMPLE_GOAL_PREV,
        changed_fields=["title", "status"],
        channel="api",
    ))
    run("目标-删除", lambda: mc.capture_goal_event(
        action="delete", goal_id="g-monthly-001", row=SAMPLE_GOAL, channel="api"
    ))

    run("待办-新建", lambda: mc.capture_todo_event(
        action="create",
        todo_id="t-042",
        row=SAMPLE_TODO,
        related_goal=SAMPLE_GOAL,
        channel="api",
    ))
    run("待办-阶段变更(完成)", lambda: mc.capture_todo_event(
        action="update",
        todo_id="t-042",
        row={**SAMPLE_TODO, "stage": "done"},
        prev=SAMPLE_TODO_PREV,
        changed_fields=["stage", "priority"],
        related_goal=SAMPLE_GOAL,
        channel="api",
    ))
    run("待办-优先级变更", lambda: mc.capture_todo_event(
        action="update",
        todo_id="t-042",
        row={**SAMPLE_TODO, "priority": "urgent"},
        prev=SAMPLE_TODO,
        changed_fields=["priority"],
        related_goal=SAMPLE_GOAL,
        channel="feishu_task",
    ))
    run("待办-删除", lambda: mc.capture_todo_event(
        action="delete", todo_id="t-042", row=SAMPLE_TODO, channel="api"
    ))

    run("实体关联-资讯", lambda: mc.capture_entity_link(
        domain="intel",
        entity_id="intel-88",
        entity_label="竞品发布新功能快讯",
        todo_id="t-042",
        goal_id="g-monthly-001",
        channel="intel_sync",
        related_todo=SAMPLE_TODO,
        related_goal=SAMPLE_GOAL,
        extra={"external_id": "ext-001"},
    ))
    run("实体关联-解除待办", lambda: mc.capture_entity_link(
        domain="comm",
        entity_id="round-7",
        entity_label="张三-产品咨询",
        todo_id="",
        goal_id="g-monthly-001",
        prev_todo="t-042",
        prev_goal="",
        channel="api",
        related_goal=SAMPLE_GOAL,
    ))
    run("实体关联-沟通分类", lambda: mc.capture_entity_link(
        domain="comm",
        entity_id="round-7",
        entity_label="张三-产品咨询",
        todo_id="t-042",
        goal_id="",
        channel="classify",
        related_todo=SAMPLE_TODO,
        related_goal=SAMPLE_GOAL,
        extra={"purpose": "consult", "link_confidence": "high"},
    ))

    run("资讯-标已读", lambda: mc.capture_intel_read(
        item_id="intel-88",
        title="竞品发布新功能快讯",
        prev_status="unread",
        new_status="read",
        tier="work",
    ))
    run("资讯-批量同步", lambda: mc.capture_intel_sync_batch(
        batch_id="batch-20260622",
        total=12,
        created=3,
        updated=8,
        rejected=1,
        sample_titles=["竞品快讯", "行业周报", "内部通告"],
    ))

    run("沟通-状态更新", lambda: mc.capture_comm_update(
        comm_id="comm-55",
        chat_label="李四",
        channel="feishu",
        audit_status="approved",
        reply_status="replied",
        is_auto=False,
        read_status="read",
        changed=["audit_status", "reply_status", "reply_body"],
        comm_row=SAMPLE_COMM_ROW,
    ))
    run("沟通-自动回复(发送)", lambda: mc.capture_auto_reply(
        round_id="round-9",
        chat_label="王五",
        sent=True,
        draft="您好，关于您咨询的排期问题，预计下周三前给出方案。",
        confidence=0.92,
        incoming_messages=SAMPLE_MESSAGES,
    ))
    run("沟通-自动回复(跳过)", lambda: mc.capture_auto_reply(
        round_id="round-10",
        chat_label="赵六",
        sent=False,
        skipped=True,
        skip_reason="消息类型为营销，不触发自动回复",
        incoming_messages=[{"sender_name": "赵六", "body": "限时优惠，点击领取", "received_at": "2026-06-22T11:00:00"}],
    ))
    run("沟通-智能分类", lambda: mc.capture_classify_round(
        round_id="round-7",
        chat_label="张三-产品咨询",
        msg_count=len(SAMPLE_MESSAGES),
        purpose="consult",
        is_high_priority=True,
        todo_id="t-042",
        goal_id="g-monthly-001",
        link_confidence="high",
        reason="用户询问交付时间节点，与当前待办主题高度相关",
        related_todo=SAMPLE_TODO,
        related_goal=SAMPLE_GOAL,
        messages=SAMPLE_MESSAGES,
    ))

    run("邮件-摘要分类", lambda: mc.capture_email_enrich(
        entity_id="email-33",
        subject="Re: 本周评审会议材料",
        sender_name="陈经理",
        sender_email="chen@example.com",
        purpose="task",
        summary="请确认评审材料中的风险项，并在周四前回复。",
        classifier="hermes",
        body="张总您好，附件是本周评审材料。请重点看第三节的风险项，如有问题请在周四前回复。谢谢。",
    ))

    run("知识库-资讯沉淀", lambda: mc.capture_kb_promote(
        intel_id="intel-88",
        destination="feishu_doc",
        intel_row=SAMPLE_INTEL,
        kb_row=SAMPLE_KB,
        created=True,
        intel_removed=True,
        display_category_label="外部文档",
        feishu_export={"url": "https://feishu.cn/docx/abc123", "skipped": False},
        related_todo=SAMPLE_TODO,
        related_goal=SAMPLE_GOAL,
    ))

    run("飞书待办同步-新建", lambda: mc.capture_todo_event(
        action="create",
        todo_id="t-feishu-01",
        row={**SAMPLE_TODO, "id": "t-feishu-01", "title": "飞书任务：提交周报"},
        channel="feishu_task",
        related_goal=SAMPLE_GOAL,
    ))
    run("飞书日历-完成", lambda: mc.capture_todo_event(
        action="update",
        todo_id="t-cal-01",
        row={**SAMPLE_TODO, "id": "t-cal-01", "title": "日历事项：1:1", "stage": "done"},
        prev={**SAMPLE_TODO, "id": "t-cal-01", "stage": "active"},
        changed_fields=["stage"],
        channel="feishu_calendar",
        related_goal=SAMPLE_GOAL,
    ))

    run("内部信封接口", lambda: mc.capture_from_envelope({
        "domain": "activity",
        "action": "event",
        "entity_id": "custom-1",
        "user_content": "用户于 2026年06月22日 在测试渠道执行了自定义操作。",
        "assistant_content": "这是一条通过内部接口传入的叙述性记录。",
    }))

    # --- validation ---
    print(f"\n\n{'#'*60}\n自检规则扫描（共 {len(CAPTURED)} 条）\n{'#'*60}")
    bad_patterns = [
        (r"\[onboarding", "残留 [onboarding 前缀"),
        (r"\bmeta:", "残留 meta: JSON"),
        (r"\bP[123]\b", "优先级代码 P1/P2/P3"),
        (r"\b(done|pending|active|blocked|abandoned)\b", "英文阶段/状态词"),
        (r"\b(high|medium|low|urgent)\b", "英文优先级词"),
        (r"\b(quarterly|monthly|short_term)\b", "英文目标层级"),
        (r"\b(replied|unreplied|approved|rejected)\b", "英文沟通状态"),
        (r"\b(notify|consult|unclassified|marketing)\b", "英文 purpose"),
        (r"\b(read|unread)\b", "英文阅读状态"),
        (r"todo_id=|goal_id=|intel_id=", "键值对式 ID 拼接"),
        (r"stage:", "代码风格 stage:"),
        (r"priority:", "代码风格 priority:"),
    ]
    issues: list[str] = []
    for idx, item in enumerate(CAPTURED, 1):
        text = item["user_content"] + "\n" + item["assistant_content"]
        for pat, desc in bad_patterns:
            if re.search(pat, text, re.I):
                issues.append(f"  第{idx}条 [{item['domain']}/{item['action']}] {desc}: 匹配 `{pat}`")
                break

    if issues:
        print("发现可能不符合叙述体规则的条目：")
        for i in issues:
            print(i)
        return 1
    print("全部通过：未发现代码风格残留。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
