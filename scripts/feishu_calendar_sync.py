#!/usr/bin/env python3
"""Sync 工作看板 todos ↔ 用户飞书日历 (Calendar v4, user_access_token).

Required env:
  FEISHU_APP_ID
  FEISHU_APP_SECRET
  FEISHU_USER_REFRESH_TOKEN  (+ OAuth scope calendar:calendar for read/write/delete)

Pull: 用户个人主日历（默认「用户」）→ 看板 todos (source=feishu)
     不包含 Agent 日历（如「冬马-hermas版本」）
Push: 看板手动新建、带 ddl 的待办 → 用户个人主日历

Proactive: calendar.calendar.event.changed_v4 Webhook + API subscription (see feishu_calendar_subscribe.py)
Catch-up: --reconcile prunes deleted events and widens consistency check
"""
import argparse
import os
import sys

DB = os.environ.get("DB", "/opt/onboarding-dashboard/data.db")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import feishu_client
import sync_state
from feishu_client import (
    ensure_calendar_event_subscription,
    feishu_configured,
    get_user_access_token,
    push_manual_todos_to_feishu_calendar,
    sync_feishu_calendar_to_board,
)


def main():
    parser = argparse.ArgumentParser(description="Feishu calendar ↔ board sync")
    parser.add_argument(
        "--reconcile",
        action="store_true",
        help="Full catch-up: prune orphan feishu todos + refresh calendar",
    )
    parser.add_argument(
        "--subscribe",
        action="store_true",
        help="Ensure API calendar event subscription (run once after OAuth)",
    )
    args = parser.parse_args()

    if not feishu_configured():
        print("SKIP: set FEISHU_APP_ID/SECRET/USER_REFRESH_TOKEN")
        return

    token = get_user_access_token()
    print("[auth] user_access_token ok")

    if args.subscribe:
        sub = ensure_calendar_event_subscription(token)
        print(f"[subscribe] {sub}")

    import sqlite3

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    stats = sync_feishu_calendar_to_board(conn, token, reconcile=args.reconcile)
    conn.close()

    print(
        "[pull] personal={personal_calendar} mode={mode} events={events} "
        "+{inserted} new ~{updated} updated skip={skipped} expired={expired_skipped} pruned={pruned}".format(
            **stats
        )
    )

    try:
        conn = sqlite3.connect(DB)
        pushed = push_manual_todos_to_feishu_calendar(conn, token)
        conn.close()
        print(f"[push] DB -> personal calendar: {pushed} pushed")
    except Exception as e:
        print(f"[push] skipped: {e}")

    conn = sqlite3.connect(DB)
    sync_state.touch_sync_state(
        conn, "feishu_calendar_last_reconcile" if args.reconcile else "feishu_calendar_last_pull"
    )
    conn.commit()
    conn.close()


if __name__ == "__main__":
    main()
