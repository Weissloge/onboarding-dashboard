"""Demo / test todo rows for onboarding-dashboard.

Seed todos (t1–t5) are inserted on first DB init via server.seed_data().
Feishu calendar sync may duplicate seed titles as fs_* rows during integration testing.

Use scripts/purge_demo_todos.py before go-live or when the board feels cluttered.
"""
from __future__ import annotations

import re
import sqlite3

SEED_TODO_IDS = frozenset({"t1", "t2", "t3", "t4", "t5"})

SEED_TODO_TITLES = frozenset(
    {
        "与+1对齐北极星交付",
        "与+2对齐Q方向",
        "产出个人签名文档",
        "SSH + API + 文档工具链路打通",
        "不看文档亲手跑一遍核心全流程",
    }
)

SYNC_TEST_TITLE_SUBSTRINGS = (
    "飞书同步测试",
    "飞书日历双向同步",
    "查看看板迭代",
    "review 本周目标",
)

# Auto-generated ids from early API / sync smoke tests (e.g. t3b430f00).
SYNC_TEST_ID_PATTERN = re.compile(r"^t[0-9a-f]{6,}$", re.I)


def is_demo_todo(row: sqlite3.Row | dict) -> bool:
    todo_id = str(row["id"] if isinstance(row, sqlite3.Row) else row.get("id", ""))
    title = str(row["title"] if isinstance(row, sqlite3.Row) else row.get("title", ""))
    source = str(row["source"] if isinstance(row, sqlite3.Row) else row.get("source", "manual"))

    if todo_id in SEED_TODO_IDS:
        return True
    if SYNC_TEST_ID_PATTERN.match(todo_id):
        return True
    if title in SEED_TODO_TITLES:
        return True
    if any(sub in title for sub in SYNC_TEST_TITLE_SUBSTRINGS):
        return True
    if source == "feishu" and title in SEED_TODO_TITLES:
        return True
    if source == "feishu" and any(sub in title for sub in SYNC_TEST_TITLE_SUBSTRINGS):
        return True
    return False


def list_demo_todos(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, title, stage, source, goal_id FROM todos ORDER BY created_at"
    ).fetchall()
    return [r for r in rows if is_demo_todo(r)]


def purge_demo_todos(conn: sqlite3.Connection) -> dict:
    conn.row_factory = sqlite3.Row
    demo_rows = list_demo_todos(conn)
    ids = [r["id"] for r in demo_rows]
    deleted = 0
    for todo_id in ids:
        conn.execute("DELETE FROM todos WHERE id=?", (todo_id,))
        deleted += 1
    conn.commit()
    return {
        "deleted": deleted,
        "ids": ids,
        "titles": [r["title"] for r in demo_rows],
    }
