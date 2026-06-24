"""Demo / test communication rows for UI development and acceptance.

All demo rows use id prefix ``demo`` and external_message_id prefix ``demo-msg-``.
Set ``ONBOARDING_DEMO_DATA=0`` after go-live purge to stop re-seeding on API restart.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone

TZ_CST = timezone(timedelta(hours=8))

# Matches demo0, demo_audit, demo-email0, demo_hp_unread_unreplied, …
DEMO_ID_PATTERN = re.compile(r"^demo([_-]|$)", re.I)
DEMO_EXTERNAL_PREFIX = "demo-msg-"

LEGACY_DEMO_IDS = (
    "demo0",
    "demo1",
    "demo2",
    "demo3",
    "demo-email0",
    "demo-email1",
    "demo_hp_unread_replied",
    "demo_p2p_unread_replied",
    "demo_group_unread_replied",
    "demo_notify_unread_replied",
    "demo_email_unread_replied",
)


def demo_data_enabled() -> bool:
    return os.environ.get("ONBOARDING_DEMO_DATA", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def is_demo_communication_id(comm_id: str) -> bool:
    return bool(DEMO_ID_PATTERN.match(comm_id or ""))


def is_demo_external_id(external_id: str) -> bool:
    return (external_id or "").startswith(DEMO_EXTERNAL_PREFIX)


def _ts(now: datetime, hours_ago: float) -> str:
    return (now - timedelta(hours=hours_ago)).isoformat()


def _feishu_samples(now: datetime) -> list[dict]:
    """Cover high-priority / p2p / group / notify × read-reply quadrants + audit pipeline."""
    base = {
        "channel": "feishu",
        "board_visible": 1,
        "auto_reply_flag": "none",
        "audit_status": "none",
        "auto_reply_draft": "",
        "reply_body": "",
        "reply_is_auto": 0,
        "sender_type": "user",
        "sender_id": "",
        "chat_id": "",
        "is_high_priority": 0,
        "classified_at": now.isoformat(),
    }

    def row(**kwargs) -> dict:
        item = dict(base)
        item.update(kwargs)
        cid = item.pop("id")
        item["id"] = cid
        item["external_message_id"] = item.get(
            "external_message_id", f"{DEMO_EXTERNAL_PREFIX}{cid}"
        )
        item["received_at"] = _ts(now, item.pop("hours_ago", 6))
        return item

    return [
        # —— 重点对话 high_priority_p2p ——
        row(
            id="demo_hp_unread_unreplied",
            conv_type="high_priority_p2p",
            purpose="task",
            read_status="unread",
            reply_status="unreplied",
            title="请在今天下班前提交 onboarding 文档初稿",
            body="请在今天下班前提交 onboarding 文档初稿，我需要 review。",
            sender_name="张明",
            chat_name="张明",
            chat_mode="p2p",
            is_high_priority=1,
            hours_ago=2,
        ),
        row(
            id="demo_hp_read_unreplied",
            conv_type="high_priority_p2p",
            purpose="consult",
            read_status="read",
            reply_status="unreplied",
            title="生产环境配置变更需要你确认",
            body="今晚 22:00 有一次配置变更，请确认是否影响你的服务。",
            sender_name="陈总监",
            chat_name="陈总监",
            chat_mode="p2p",
            is_high_priority=1,
            hours_ago=8,
        ),
        row(
            id="demo_hp_read_replied",
            conv_type="high_priority_p2p",
            purpose="task",
            read_status="read",
            reply_status="replied",
            title="客户演示材料能否今晚发我？",
            body="客户演示材料能否今晚发我？PPT 和 demo 脚本都需要。",
            sender_name="刘产品",
            chat_name="刘产品",
            chat_mode="p2p",
            is_high_priority=1,
            reply_body="好的，23:00 前发你第一版。",
            hours_ago=4,
        ),
        row(
            id="demo_hp_read_replied_2",
            conv_type="high_priority_p2p",
            purpose="notify",
            read_status="read",
            reply_status="replied",
            title="周会时间改到周三 15:00",
            body="周会时间改到周三 15:00，请更新日历。",
            sender_name="秘书小林",
            chat_name="秘书小林",
            chat_mode="p2p",
            is_high_priority=1,
            reply_body="收到，已改日历。",
            hours_ago=30,
        ),
        # —— 点对点 p2p（非高优）——
        row(
            id="demo_p2p_unread_unreplied",
            conv_type="p2p",
            purpose="consult",
            read_status="unread",
            reply_status="unreplied",
            title="这个 API 的鉴权方式你清楚吗？",
            body="这个 API 的鉴权方式你清楚吗？我想对齐一下实现方案。",
            sender_name="王芳",
            chat_name="王芳",
            chat_mode="p2p",
            hours_ago=6,
        ),
        row(
            id="demo_p2p_read_unreplied",
            conv_type="p2p",
            purpose="unclassified",
            read_status="read",
            reply_status="unreplied",
            title="午饭一起？",
            body="午饭一起？楼下新开了家湘菜。",
            sender_name="赵同事",
            chat_name="赵同事",
            chat_mode="p2p",
            hours_ago=12,
        ),
        row(
            id="demo_p2p_unread_auto_replied",
            conv_type="p2p",
            purpose="consult",
            read_status="unread",
            reply_status="replied",
            title="文档里的时序图能帮忙看下吗？",
            body="文档里的时序图能帮忙看下吗？感觉第二步和第三步顺序有问题。",
            sender_name="孙工",
            chat_name="孙工",
            chat_mode="p2p",
            reply_body="第二步应在登录之后，常见 4xx 见 wiki/API-Errors。",
            reply_is_auto=1,
            hours_ago=3,
        ),
        row(
            id="demo_p2p_read_replied",
            conv_type="p2p",
            purpose="notify",
            read_status="read",
            reply_status="replied",
            title="GitHub PR #42 已 merge",
            body="GitHub PR #42 已 merge，记得拉一下 main。",
            sender_name="周同学",
            chat_name="周同学",
            chat_mode="p2p",
            reply_body="已拉，感谢提醒。",
            hours_ago=40,
        ),
        # —— 群聊（人发）——
        row(
            id="demo_group_unread_unreplied",
            conv_type="group",
            purpose="notify",
            read_status="unread",
            reply_status="unreplied",
            title="下周一起调整 standup 时间",
            body="【公告】下周一起 standup 调整为 10:30，请知悉。",
            sender_name="管理员",
            chat_name="研发全员群",
            chat_mode="group",
            chat_id="demo-chat-rd-all",
            hours_ago=5,
        ),
        row(
            id="demo_group_read_unreplied",
            conv_type="group",
            purpose="task",
            read_status="read",
            reply_status="unreplied",
            title="@你 能否帮忙 review 这个 PR？",
            body="@你 能否帮忙 review 这个 PR？链接在 thread 里。",
            sender_name="前端-小李",
            chat_name="研发全员群",
            chat_mode="group",
            chat_id="demo-chat-rd-all",
            mentions_me=1,
            hours_ago=10,
        ),
        row(
            id="demo_group_read_replied",
            conv_type="group",
            purpose="consult",
            read_status="read",
            reply_status="replied",
            title="部署窗口是今晚还是明早？",
            body="部署窗口是今晚还是明早？我这边可以配合。",
            sender_name="运维-老王",
            chat_name="发布协调群",
            chat_mode="group",
            chat_id="demo-chat-release",
            reply_body="明早 9:00 窗口可以。",
            hours_ago=7,
        ),
        row(
            id="demo_group_read_replied_2",
            conv_type="group",
            purpose="notify",
            read_status="read",
            reply_status="replied",
            title="会议室 B201 已预订",
            body="会议室 B201 已预订，14:00-15:00 需求评审。",
            sender_name="行政",
            chat_name="项目协作群",
            chat_mode="group",
            chat_id="demo-chat-project",
            reply_body="收到，我会准时参加。",
            hours_ago=50,
        ),
        # —— 通知号 / 公众号 ——
        row(
            id="demo_notify_unread_unreplied",
            conv_type="group",
            purpose="notify",
            read_status="unread",
            reply_status="unreplied",
            title="你有一条审批待处理",
            body="你有一条审批待处理：费用报销 #1024，请在飞书中处理。",
            sender_name="通知助手",
            chat_name="通知助手",
            chat_mode="group",
            sender_type="app",
            chat_id="demo-chat-notify-bot",
            hours_ago=1,
        ),
        row(
            id="demo_notify_read_unreplied",
            conv_type="group",
            purpose="notify",
            read_status="read",
            reply_status="unreplied",
            title="系统维护通知",
            body="系统将于周日 02:00-04:00 维护，期间部分功能不可用。",
            sender_name="飞书助手",
            chat_name="飞书助手",
            chat_mode="group",
            sender_type="app",
            chat_id="demo-chat-feishu-bot",
            hours_ago=18,
        ),
        row(
            id="demo_notify_read_replied",
            conv_type="group",
            purpose="task",
            read_status="read",
            reply_status="replied",
            title="打卡提醒",
            body="今日尚未打卡，请及时完成考勤打卡。",
            sender_name="考勤机器人",
            chat_name="考勤机器人",
            chat_mode="group",
            sender_type="app",
            chat_id="demo-chat-attendance",
            reply_body="已打卡。",
            hours_ago=2.5,
        ),
        row(
            id="demo_notify_read_replied_2",
            conv_type="group",
            purpose="notify",
            read_status="read",
            reply_status="replied",
            title="周报提交提醒",
            body="请在今天 18:00 前提交本周周报。",
            sender_name="通知助手",
            chat_name="通知助手",
            chat_mode="group",
            sender_type="app",
            chat_id="demo-chat-notify-bot",
            reply_body="已提交。",
            hours_ago=36,
        ),
        # —— 自动回复 · 待审计 / 已审计 ——
        row(
            id="demo_audit",
            conv_type="p2p",
            purpose="consult",
            read_status="unread",
            reply_status="unreplied",
            title="这个接口的错误码文档在哪里？",
            body="这个接口的错误码文档在哪里？我想对齐一下返回给前端的格式。",
            sender_name="王芳",
            chat_name="王芳",
            chat_mode="p2p",
            auto_reply_flag="eligible",
            audit_status="pending",
            auto_reply_draft=(
                "错误码说明在 wiki/API-Errors，常见 4xx 见表格第二节；"
                "如需我整理成一页给前端可以说一声。"
            ),
            hours_ago=1,
        ),
        row(
            id="demo_audit_done",
            conv_type="p2p",
            purpose="consult",
            read_status="read",
            reply_status="replied",
            title="数据库只读账号什么时候能开？",
            body="数据库只读账号什么时候能开？我需要查一下线上数据。",
            sender_name="李雷",
            chat_name="李雷",
            chat_mode="p2p",
            auto_reply_flag="eligible",
            audit_status="approved",
            auto_reply_draft="只读账号预计明天上午开通，届时发你连接串。",
            reply_body="只读账号预计明天上午开通，届时发你连接串。",
            reply_is_auto=1,
            hours_ago=28,
        ),
    ]


def _email_samples(now: datetime) -> list[dict]:
    base = {
        "channel": "email",
        "conv_type": "group",
        "board_visible": 1,
        "chat_mode": "email",
        "msg_type": "email",
        "to_me": 1,
        "in_spam": 0,
        "auto_reply_flag": "none",
        "audit_status": "none",
        "auto_reply_draft": "",
        "reply_body": "",
        "reply_is_auto": 0,
        "sender_type": "user",
        "is_high_priority": 0,
        "classified_at": now.isoformat(),
    }

    def row(**kwargs) -> dict:
        item = dict(base)
        item.update(kwargs)
        cid = item.pop("id")
        item["id"] = cid
        subj = item["title"]
        item["chat_name"] = (subj or "")[:60]
        item["external_message_id"] = item.get(
            "external_message_id", f"{DEMO_EXTERNAL_PREFIX}{cid}"
        )
        item["received_at"] = _ts(now, item.pop("hours_ago", 6))
        return item

    return [
        row(
            id="demo_email_unread_unreplied",
            purpose="task",
            read_status="unread",
            reply_status="unreplied",
            title="Re: onboarding 文档 review 时间",
            body="你好，想确认一下你方便周一下午做文档 review 吗？",
            sender_name="张明",
            sender_email="zhang@example.com",
            hours_ago=5,
        ),
        row(
            id="demo_email_read_unreplied",
            purpose="task",
            read_status="read",
            reply_status="unreplied",
            title="[Jira] PROJ-128 分配给你",
            body="你有一个新的 Jira 任务待处理，请查收。",
            sender_name="Jira",
            sender_email="jira@example.com",
            hours_ago=20,
        ),
        row(
            id="demo_email_read_replied",
            conv_type="group",
            purpose="consult",
            read_status="read",
            reply_status="replied",
            title="关于合同条款的一个疑问",
            body="关于合同条款第 7 条，能否帮忙确认一下适用范围？",
            sender_name="法务",
            sender_email="legal@example.com",
            reply_body="第 7 条仅适用于 SaaS 订阅，不含定制开发。",
            hours_ago=4,
        ),
        row(
            id="demo_email_read_replied_2",
            purpose="notify",
            read_status="read",
            reply_status="replied",
            title="会议邀请：Q2 复盘",
            body="邀请你参加 Q2 复盘会议，时间周四 16:00。",
            sender_name="HR",
            sender_email="hr@example.com",
            reply_body="接受邀请。",
            hours_ago=48,
        ),
    ]


def all_demo_samples(now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(tz=TZ_CST)
    return _feishu_samples(now) + _email_samples(now)


def all_demo_ids() -> list[str]:
    return [s["id"] for s in all_demo_samples()] + list(LEGACY_DEMO_IDS)


def _upsert_row(conn, row: dict) -> None:
    cols = [
        "id",
        "channel",
        "conv_type",
        "purpose",
        "read_status",
        "reply_status",
        "title",
        "body",
        "sender_name",
        "chat_name",
        "sender_email",
        "sender_type",
        "sender_id",
        "chat_id",
        "is_high_priority",
        "chat_mode",
        "received_at",
        "external_message_id",
        "classified_at",
        "reply_body",
        "reply_is_auto",
        "board_visible",
        "auto_reply_flag",
        "audit_status",
        "auto_reply_draft",
        "msg_type",
        "to_me",
        "in_spam",
        "mentions_me",
    ]
    defaults = {
        "sender_email": "",
        "sender_type": "user",
        "sender_id": "",
        "chat_id": "",
        "is_high_priority": 0,
        "reply_body": "",
        "reply_is_auto": 0,
        "board_visible": 1,
        "auto_reply_flag": "none",
        "audit_status": "none",
        "auto_reply_draft": "",
        "msg_type": "",
        "to_me": 0,
        "in_spam": 0,
        "mentions_me": 0,
    }
    values = []
    for col in cols:
        val = row.get(col, defaults.get(col, ""))
        if col in ("is_high_priority", "reply_is_auto", "board_visible", "to_me", "in_spam", "mentions_me"):
            val = 1 if val else 0
        values.append(val)

    placeholders = ",".join("?" for _ in cols)
    update_set = ", ".join(f"{c}=excluded.{c}" for c in cols if c != "id")
    conn.execute(
        f"""
        INSERT INTO communications({",".join(cols)})
        VALUES ({placeholders})
        ON CONFLICT(id) DO UPDATE SET {update_set}, updated_at=datetime('now')
        """,
        values,
    )


def repair_read_reply_coherence(conn) -> int:
    """Manual reply implies read; only auto-reply may stay unread+replied."""
    cur = conn.execute(
        """
        UPDATE communications SET read_status='read', updated_at=datetime('now')
        WHERE reply_status='replied'
          AND read_status='unread'
          AND COALESCE(reply_is_auto, 0)=0
        """
    )
    return cur.rowcount


def seed_all(conn, *, force: bool = False) -> dict:
    """Upsert all demo rows (idempotent). Respects ONBOARDING_DEMO_DATA unless force=True."""
    if not force and not demo_data_enabled():
        return {"enabled": False, "upserted": 0, "skipped": "ONBOARDING_DEMO_DATA=0"}

    import feishu_im_client
    import email_client

    feishu_im_client.ensure_communications_table(conn)
    email_client.migrate_email_columns(conn)

    samples = all_demo_samples()
    for row in samples:
        _upsert_row(conn, row)

    removed_legacy = purge_legacy_demo_ids(conn)
    fixed_coherence = repair_read_reply_coherence(conn)
    try:
        import feishu_im_client as fim

        repair = fim.repair_communications_display(conn)
    except Exception:
        repair = {}

    return {
        "enabled": True,
        "upserted": len(samples),
        "legacy_removed": removed_legacy,
        "coherence_fixed": fixed_coherence,
        "repair": repair,
    }


def purge_legacy_demo_ids(conn) -> int:
    """Remove old demo0-demo3 / demo-email* ids superseded by structured demo_* ids."""
    n = 0
    for cid in LEGACY_DEMO_IDS:
        cur = conn.execute("DELETE FROM communications WHERE id=?", (cid,))
        n += cur.rowcount
    return n


def purge_all(conn) -> dict:
    """Delete every demo/test communication row."""
    ids = all_demo_ids()
    deleted = 0
    for cid in ids:
        cur = conn.execute("DELETE FROM communications WHERE id=?", (cid,))
        deleted += cur.rowcount

    cur = conn.execute(
        """
        DELETE FROM communications
        WHERE id LIKE 'demo%' OR id LIKE 'demo-%'
           OR external_message_id LIKE ?
        """,
        (f"{DEMO_EXTERNAL_PREFIX}%",),
    )
    deleted += cur.rowcount

    repair_read_reply_coherence(conn)

    # Orphan rounds
    try:
        conn.execute(
            """
            DELETE FROM conversation_rounds
            WHERE chat_id LIKE 'demo-chat-%'
            """
        )
    except Exception:
        pass

    return {"deleted": deleted, "ids_checked": len(ids)}


def demo_matrix_summary() -> list[dict]:
    """Human-readable matrix for docs."""
    rows = []
    for s in all_demo_samples():
        rows.append(
            {
                "id": s["id"],
                "tab": _tab_label(s),
                "read": s["read_status"],
                "reply": s["reply_status"],
                "note": s.get("title", "")[:40],
            }
        )
    return rows


def _tab_label(s: dict) -> str:
    if s["channel"] == "email":
        return "邮件"
    ct = s.get("conv_type", "")
    if ct == "high_priority_p2p":
        return "重点对话"
    if ct == "p2p":
        if s.get("audit_status") == "pending":
            return "点对点 · 待审计"
        if s.get("audit_status") == "approved":
            return "点对点 · 已审计"
        return "点对点"
    if s.get("sender_type") == "app" or "助手" in (s.get("sender_name") or ""):
        return "群聊 · 通知号"
    return "群聊"
