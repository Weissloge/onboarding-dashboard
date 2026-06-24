#!/usr/bin/env python3
"""Sync 工作看板 todos ↔ 飞书任务 (Task v2, user_access_token).

Required env:
  FEISHU_APP_ID
  FEISHU_APP_SECRET
  FEISHU_USER_REFRESH_TOKEN

Optional:
  DB  — SQLite path, default /opt/onboarding-dashboard/data.db

Pull: 飞书「我负责的」未完成任务 → 看板 todos (source=feishu_task)
Push: 看板标记 done → 飞书 completed_at
"""
import os
import sqlite3
import sys

DB = os.environ.get("DB", "/opt/onboarding-dashboard/data.db")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from feishu_client import feishu_configured, get_user_access_token, sync_feishu_task_to_board


def main():
    if not feishu_configured():
        print("SKIP: set FEISHU_APP_ID, FEISHU_APP_SECRET, FEISHU_USER_REFRESH_TOKEN")
        return

    token = get_user_access_token()
    print("[auth] user_access_token ok")

    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")

    stats = sync_feishu_task_to_board(conn, token)
    conn.close()

    print(
        "[sync] pull: +{inserted} new, ~{updated} updated, "
        "{pulled_done} done-from-feishu | push: {pushed_done} completed-on-feishu | "
        "remote incomplete: {incomplete_remote}".format(**stats)
    )


if __name__ == "__main__":
    main()
