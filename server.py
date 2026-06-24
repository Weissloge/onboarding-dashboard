"""
工作看板后端 API — FastAPI + SQLite
数据模型：goals → todos（目标下直接挂待办；短期目标即原「行动项」粒度）
"""
import sqlite3
import uuid
import os
import logging
import re
from datetime import datetime, timedelta
from contextlib import asynccontextmanager
from typing import Literal, Optional

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

DB = os.environ.get("DB_PATH", "/opt/onboarding-dashboard/data.db")
logger = logging.getLogger("onboarding")

GOAL_STATUSES = ("active", "done", "abandoned")
TODO_STAGES = ("pending", "active", "done", "blocked", "abandoned")
TODO_DOMAINS = ("work", "life", "learning")
DDL_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}(\s\d{2}:\d{2})?$")
MAX_DETAIL_LEN = 500
TODO_PRIORITY_ORDER = """
CASE priority
  WHEN 'urgent' THEN 4
  WHEN 'high' THEN 3
  WHEN 'medium' THEN 2
  WHEN 'low' THEN 1
  ELSE 0
END DESC
"""


def normalize_ddl(ddl: Optional[str]) -> Optional[str]:
    if ddl is None or ddl == "":
        return None
    if not DDL_PATTERN.match(ddl.strip()):
        raise HTTPException(400, "ddl must be YYYY-MM-DD or YYYY-MM-DD HH:mm")
    return ddl.strip()


def normalize_detail(text: Optional[str]) -> str:
    if text is None:
        return ""
    text = str(text).strip()
    if len(text) > MAX_DETAIL_LEN:
        raise HTTPException(400, f"detail must be at most {MAX_DETAIL_LEN} characters")
    return text


def validate_todo_stage(stage: str) -> str:
    if stage not in TODO_STAGES:
        raise HTTPException(400, f"stage must be one of: {', '.join(TODO_STAGES)}")
    return stage


def normalize_todo_domain(domain: str) -> str:
    if domain == "personal":
        return "life"
    return domain


def validate_todo_domain(domain: str) -> str:
    domain = normalize_todo_domain(domain)
    if domain not in TODO_DOMAINS:
        raise HTTPException(400, f"domain must be one of: {', '.join(TODO_DOMAINS)}")
    return domain


def validate_todo_goal_id(conn: sqlite3.Connection, goal_id: Optional[str]) -> Optional[str]:
    goal_id = goal_id or None
    if goal_id:
        exists = conn.execute("SELECT id FROM goals WHERE id=?", (goal_id,)).fetchone()
        if not exists:
            raise HTTPException(400, "goal_id not found")
    return goal_id


def _memory_fetch_goal(conn: sqlite3.Connection, goal_id: Optional[str]) -> Optional[dict]:
    if not goal_id:
        return None
    row = conn.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
    return dict(row) if row else None


def _memory_fetch_todo(
    conn: sqlite3.Connection, todo_id: Optional[str]
) -> Optional[dict]:
    if not todo_id:
        return None
    row = conn.execute("SELECT * FROM todos WHERE id=?", (todo_id,)).fetchone()
    return dict(row) if row else None


def apply_todo_feishu_sync(
    conn: sqlite3.Connection,
    todo_id: str,
    row_dict: dict,
    prev_row: dict,
    changed_fields: dict,
) -> dict:
    """Calendar create/update/delete + task complete/reopen after todo write."""
    try:
        import feishu_client

        if not feishu_client.feishu_configured():
            return row_dict
        token = feishu_client.get_user_access_token()
        calendar_touch = changed_fields.keys() & {"title", "ddl", "stage", "note"}
        if calendar_touch:
            feishu_client.sync_todo_calendar(conn, row_dict, token)
            row = conn.execute("SELECT * FROM todos WHERE id=?", (todo_id,)).fetchone()
            row_dict = dict(row)
        prev_stage = prev_row.get("stage")
        new_stage = row_dict.get("stage")
        guid = (row_dict.get("feishu_task_guid") or "").strip()
        if guid and "stage" in changed_fields:
            if new_stage == "done" and prev_stage != "done":
                feishu_client.complete_task(token, guid)
            elif prev_stage == "done" and new_stage != "done":
                feishu_client.reopen_task(token, guid)
            conn.execute(
                "UPDATE todos SET feishu_synced_at=? WHERE id=?",
                (datetime.now().isoformat(), todo_id),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM todos WHERE id=?", (todo_id,)).fetchone()
            row_dict = dict(row)
    except Exception as e:
        logger.warning("feishu sync failed for %s: %s", todo_id, e)
    return row_dict


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS goals (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            level TEXT NOT NULL CHECK(level IN ('quarterly','monthly','short_term')),
            status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','done','abandoned')),
            parent_goal_id TEXT REFERENCES goals(id),
            description TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS todos (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            domain TEXT NOT NULL DEFAULT 'work',
            stage TEXT NOT NULL DEFAULT 'pending' CHECK(stage IN ('pending','active','done','blocked')),
            priority TEXT NOT NULL DEFAULT 'medium' CHECK(priority IN ('low','medium','high','urgent')),
            ddl TEXT,
            contact TEXT,
            deliverable TEXT,
            note TEXT,
            goal_id TEXT REFERENCES goals(id),
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_goals_parent ON goals(parent_goal_id);
        CREATE INDEX IF NOT EXISTS idx_goals_level ON goals(level);
        CREATE INDEX IF NOT EXISTS idx_todos_goal ON todos(goal_id);
    """)
    conn.commit()
    conn.close()


def migrate_abandoned_status():
    conn = get_db()
    try:
        conn.execute("BEGIN")
        conn.execute(
            "INSERT INTO goals(id,title,level,status) VALUES('__migrate_test__','t','quarterly','abandoned')"
        )
        conn.execute("DELETE FROM goals WHERE id='__migrate_test__'")
        conn.execute("COMMIT")
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK")
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.executescript("""
            CREATE TABLE goals_new (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                level TEXT NOT NULL CHECK(level IN ('quarterly','monthly','short_term')),
                status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','done','abandoned')),
                parent_goal_id TEXT,
                description TEXT DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            INSERT INTO goals_new SELECT * FROM goals;
            DROP TABLE goals;
            ALTER TABLE goals_new RENAME TO goals;
            CREATE INDEX IF NOT EXISTS idx_goals_parent ON goals(parent_goal_id);
            CREATE INDEX IF NOT EXISTS idx_goals_level ON goals(level);
        """)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.commit()
    conn.close()


def seed_data():
    """Optional dev seed — never runs on production unless ONBOARDING_SEED_DATA=1."""
    if os.environ.get("ONBOARDING_SEED_DATA", "").strip().lower() not in (
        "1",
        "true",
        "yes",
    ):
        return
    conn = get_db()
    count = conn.execute("SELECT COUNT(*) FROM goals").fetchone()[0]
    if count > 0:
        conn.close()
        return
    goals = [
        ("q1", "Q2 入职与团队融入", "quarterly", "active", None),
        ("m1", "首月站稳", "monthly", "active", "q1"),
        ("s1", "第一周：极速锁定 + 跑通单点", "short_term", "done", "m1"),
        ("s2", "第二周：功能加固 + 深度梳理 + 视野扩展", "short_term", "active", "m1"),
        ("s3", "第三周：第一个交付物全链路落地闭环", "short_term", "active", "m1"),
        ("s4", "第四周：沉淀认知 + 对齐下半场", "short_term", "active", "m1"),
        ("q2", "初步完成战略规划", "quarterly", "active", None),
    ]
    for g in goals:
        conn.execute(
            "INSERT INTO goals(id,title,level,status,parent_goal_id) VALUES(?,?,?,?,?)", g
        )
    todos = [
        ("t1", "与+1对齐北极星交付", "work", "done", "high", "Day 1", "s1"),
        ("t2", "与+2对齐Q方向", "work", "done", "high", "Day 3", "s1"),
        ("t3", "产出个人签名文档", "work", "done", "high", "Day 1", "s1"),
        ("t4", "SSH + API + 文档工具链路打通", "work", "active", "medium", "Week 2", "s2"),
        ("t5", "不看文档亲手跑一遍核心全流程", "work", "active", "high", "Week 2", "s2"),
    ]
    for t in todos:
        conn.execute(
            "INSERT INTO todos(id,title,domain,stage,priority,ddl,goal_id) VALUES(?,?,?,?,?,?,?)",
            t,
        )
    conn.commit()
    conn.close()


def migrate_todo_feishu_columns():
    conn = get_db()
    try:
        import feishu_client

        feishu_client.ensure_todo_feishu_columns(conn)
        feishu_client.ensure_feishu_sync_exclusions(conn)
    except Exception as e:
        logger.warning("feishu column migration skipped: %s", e)
    conn.close()


def migrate_todo_abandoned_stage():
    conn = get_db()
    try:
        conn.execute("BEGIN")
        conn.execute(
            "INSERT INTO todos(id,title,domain,stage,priority) "
            "VALUES('__migrate_todo_ab__','t','work','abandoned','medium')"
        )
        conn.execute("DELETE FROM todos WHERE id='__migrate_todo_ab__'")
        conn.execute("COMMIT")
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK")
        conn.execute("PRAGMA foreign_keys=OFF")
        base_cols = [
            "id", "title", "domain", "stage", "priority", "ddl", "contact",
            "deliverable", "note", "goal_id", "action_id", "created_at", "updated_at",
        ]
        feishu_cols = ["source", "feishu_event_id", "feishu_task_guid", "feishu_synced_at"]
        existing_cols = {r[1] for r in conn.execute("PRAGMA table_info(todos)")}
        copy_cols = [c for c in base_cols if c in existing_cols] + [
            c for c in feishu_cols if c in existing_cols
        ]
        conn.executescript("""
            CREATE TABLE todos_new (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                domain TEXT NOT NULL DEFAULT 'work',
                stage TEXT NOT NULL DEFAULT 'pending'
                    CHECK(stage IN ('pending','active','done','blocked','abandoned')),
                priority TEXT NOT NULL DEFAULT 'medium'
                    CHECK(priority IN ('low','medium','high','urgent')),
                ddl TEXT,
                contact TEXT,
                deliverable TEXT,
                note TEXT,
                goal_id TEXT REFERENCES goals(id),
                action_id TEXT REFERENCES actions(id),
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                source TEXT DEFAULT 'manual',
                feishu_event_id TEXT DEFAULT '',
                feishu_task_guid TEXT DEFAULT '',
                feishu_synced_at TEXT DEFAULT ''
            );
        """)
        col_list = ", ".join(copy_cols)
        conn.execute(f"INSERT INTO todos_new ({col_list}) SELECT {col_list} FROM todos")
        conn.executescript("""
            DROP TABLE todos;
            ALTER TABLE todos_new RENAME TO todos;
            CREATE INDEX IF NOT EXISTS idx_todos_goal ON todos(goal_id);
            CREATE INDEX IF NOT EXISTS idx_todos_action ON todos(action_id);
        """)
        conn.execute("PRAGMA foreign_keys=ON")
        conn.commit()
    conn.close()


def migrate_drop_actions():
    """Remove Action layer — todos attach to goals directly."""
    conn = get_db()
    has_actions = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='actions'"
    ).fetchone()
    todo_cols = {r[1] for r in conn.execute("PRAGMA table_info(todos)")}
    if "action_id" not in todo_cols and not has_actions:
        conn.close()
        return

    conn.execute("PRAGMA foreign_keys=OFF")
    if has_actions:
        conn.execute(
            """
            UPDATE todos SET goal_id = (
                SELECT goal_id FROM actions WHERE actions.id = todos.action_id
            )
            WHERE action_id IS NOT NULL AND (goal_id IS NULL OR goal_id = '')
            """
        )

    if "action_id" in todo_cols:
        existing_cols = {r[1] for r in conn.execute("PRAGMA table_info(todos)")}
        feishu_cols = [
            "source", "feishu_event_id", "feishu_task_guid",
            "feishu_synced_at", "feishu_calendar_id",
        ]
        base_cols = [
            "id", "title", "domain", "stage", "priority", "ddl", "contact",
            "deliverable", "note", "goal_id", "created_at", "updated_at",
        ]
        copy_cols = base_cols + [c for c in feishu_cols if c in existing_cols]
        conn.executescript(
            """
            CREATE TABLE todos_new (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                domain TEXT NOT NULL DEFAULT 'work',
                stage TEXT NOT NULL DEFAULT 'pending'
                    CHECK(stage IN ('pending','active','done','blocked','abandoned')),
                priority TEXT NOT NULL DEFAULT 'medium'
                    CHECK(priority IN ('low','medium','high','urgent')),
                ddl TEXT,
                contact TEXT,
                deliverable TEXT,
                note TEXT,
                goal_id TEXT REFERENCES goals(id),
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                source TEXT DEFAULT 'manual',
                feishu_event_id TEXT DEFAULT '',
                feishu_task_guid TEXT DEFAULT '',
                feishu_synced_at TEXT DEFAULT '',
                feishu_calendar_id TEXT DEFAULT ''
            );
            """
        )
        col_list = ", ".join(copy_cols)
        conn.execute(f"INSERT INTO todos_new ({col_list}) SELECT {col_list} FROM todos")
        conn.executescript(
            """
            DROP TABLE todos;
            ALTER TABLE todos_new RENAME TO todos;
            CREATE INDEX IF NOT EXISTS idx_todos_goal ON todos(goal_id);
            """
        )

    if has_actions:
        conn.execute("DROP TABLE IF EXISTS actions")
        conn.execute("DROP INDEX IF EXISTS idx_actions_goal")
        conn.execute("DROP INDEX IF EXISTS idx_todos_action")

    conn.execute("PRAGMA foreign_keys=ON")
    conn.commit()
    conn.close()


def migrate_personal_domain():
    conn = get_db()
    conn.execute("UPDATE todos SET domain='life' WHERE domain='personal'")
    conn.commit()
    conn.close()


COMM_CONV_TYPES = ("high_priority_p2p", "p2p", "group")
COMM_PURPOSES = ("notify", "task", "consult", "unclassified", "marketing")
COMM_READ_STATUSES = ("read", "unread")
COMM_REPLY_STATUSES = ("replied", "unreplied")
COMM_AUTO_REPLY_FLAGS = ("none", "eligible", "skipped")
COMM_AUDIT_STATUSES = ("none", "pending", "approved", "rejected", "sent")


def migrate_communications():
    conn = get_db()
    try:
        import feishu_im_client
        import communication_auto_reply
        import communication_rounds

        feishu_im_client.ensure_communications_table(conn)
        communication_rounds.ensure_conversation_rounds_schema(conn)
        import communication_visibility

        communication_visibility.migrate_visibility_columns(conn)
        try:
            import communication_demo_data

            communication_demo_data.seed_all(conn)
        except Exception as e_demo:
            logger.warning("demo communications seed skipped: %s", e_demo)
        try:
            import email_client

            email_client.migrate_email_columns(conn)
        except Exception as e3:
            logger.warning("email migrate skipped: %s", e3)
        try:
            import communication_read_sync

            communication_read_sync.migrate_read_sync_columns(conn)
        except Exception as e7:
            logger.warning("read sync migrate skipped: %s", e7)
        try:
            communication_visibility.recompute_all_visibility(conn)
        except Exception as e2:
            logger.warning("visibility recompute on migrate skipped: %s", e2)
        try:
            feishu_im_client.repair_communications_display(conn)
        except Exception as e4:
            logger.warning("communications display repair on migrate skipped: %s", e4)
        try:
            conn.execute(
                """
                UPDATE communications SET
                    reply_body=auto_reply_draft,
                    reply_is_auto=1
                WHERE reply_status='replied'
                  AND audit_status IN ('approved', 'sent')
                  AND COALESCE(reply_body, '')=''
                  AND COALESCE(auto_reply_draft, '')!=''
                """
            )
        except Exception as e5:
            logger.warning("reply_body backfill skipped: %s", e5)
        try:
            import communication_demo_data

            communication_demo_data.repair_read_reply_coherence(conn)
        except Exception as e6:
            logger.warning("read/reply coherence repair skipped: %s", e6)
        conn.commit()
    except Exception as e:
        logger.warning("communications migration skipped: %s", e)
    conn.close()


def default_communications_cutoff() -> str:
    return (datetime.now() - timedelta(days=2)).isoformat()


def delete_goal_cascade(conn: sqlite3.Connection, goal_id: str):
    children = conn.execute(
        "SELECT id FROM goals WHERE parent_goal_id=?", (goal_id,)
    ).fetchall()
    for child in children:
        delete_goal_cascade(conn, child["id"])
    conn.execute("DELETE FROM todos WHERE goal_id=?", (goal_id,))
    conn.execute("DELETE FROM goals WHERE id=?", (goal_id,))


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    migrate_abandoned_status()
    migrate_todo_abandoned_stage()
    migrate_todo_feishu_columns()
    migrate_personal_domain()
    migrate_drop_actions()
    migrate_communications()
    try:
        import intel_client

        conn = get_db()
        intel_client.ensure_intel_tables(conn)
        import intel_bilibili
        import intel_sources_catalog

        intel_bilibili.ensure_default_sources(conn)
        intel_sources_catalog.ensure_recommended_sources(conn)
        conn.close()
    except Exception as e:
        logger.warning("intel migration skipped: %s", e)
    try:
        import knowledge_client

        conn = get_db()
        knowledge_client.ensure_kb_tables(conn)
        conn.close()
    except Exception as e:
        logger.warning("knowledge migration skipped: %s", e)
    try:
        import assistant_service

        conn = get_db()
        assistant_service.ensure_assistant_table(conn)
        conn.close()
    except Exception as e:
        logger.warning("assistant migration skipped: %s", e)
    try:
        import embedding_client

        embedding_client.start_warmup_background()
    except Exception as e:
        logger.warning("embedding warmup skipped: %s", e)
    seed_data()
    yield


app = FastAPI(title="工作看板 API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)

import embedding_openai_api

embedding_openai_api.register_embedding_routes(app)


@app.middleware("http")
async def board_auth_middleware(request: Request, call_next):
    import board_auth

    path = request.url.path
    if not path.startswith("/api/") or path in board_auth.PUBLIC_API_PATHS:
        return await call_next(request)
    if path.startswith("/api/internal/"):
        return await call_next(request)
    if not board_auth.is_auth_enabled():
        return await call_next(request)
    if board_auth.verify_session(request.cookies.get(board_auth.COOKIE_NAME)):
        return await call_next(request)
    return JSONResponse({"detail": "Authentication required"}, status_code=401)


class AuthLogin(BaseModel):
    password: str = ""


def _cookie_secure() -> bool:
    return os.environ.get("ONBOARDING_COOKIE_SECURE", "1").strip().lower() in ("1", "true", "yes")


@app.get("/api/auth/status")
def auth_status(request: Request):
    import board_auth

    cookie = request.cookies.get(board_auth.COOKIE_NAME)
    enabled = board_auth.is_auth_enabled()
    return {
        "auth_enabled": enabled,
        "logged_in": board_auth.verify_session(cookie) if enabled else True,
        "session_hours": board_auth.SESSION_TTL // 3600,
    }


@app.post("/api/auth/login")
def auth_login(body: AuthLogin, response: Response):
    import board_auth

    if not board_auth.is_auth_enabled():
        return {"ok": True, "message": "Auth not enabled"}
    if not board_auth.verify_password(body.password):
        raise HTTPException(401, "Invalid password")
    cookie_val = board_auth.create_session()
    response.set_cookie(
        key=board_auth.COOKIE_NAME,
        value=cookie_val,
        httponly=True,
        max_age=board_auth.cookie_max_age(),
        samesite="lax",
        path="/",
        secure=_cookie_secure(),
    )
    return {"ok": True}


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response):
    import board_auth

    board_auth.invalidate_session(request.cookies.get(board_auth.COOKIE_NAME))
    response.delete_cookie(board_auth.COOKIE_NAME, path="/")
    return {"ok": True}


GOAL_LEVELS = ("quarterly", "monthly", "short_term")
GOAL_PARENT_LEVEL = {
    "monthly": ("quarterly",),
    "short_term": ("monthly", "quarterly"),
}
GOAL_CHILD_LEVEL = {
    "quarterly": ("monthly",),
    "monthly": ("short_term",),
    "short_term": (),
}


def goal_level_rank(level: str) -> int:
    return {"quarterly": 0, "monthly": 1, "short_term": 2}.get(level, 99)


def collect_descendant_ids(conn: sqlite3.Connection, goal_id: str) -> set:
    ids: set = set()
    queue = [goal_id]
    while queue:
        gid = queue.pop()
        rows = conn.execute(
            "SELECT id FROM goals WHERE parent_goal_id=?", (gid,)
        ).fetchall()
        for row in rows:
            cid = row["id"]
            if cid not in ids:
                ids.add(cid)
                queue.append(cid)
    return ids


def validate_goal_parent(
    conn: sqlite3.Connection, goal_id: str, goal_level: str, parent_goal_id: Optional[str]
) -> Optional[str]:
    parent_goal_id = parent_goal_id or None
    if not parent_goal_id:
        return None
    if goal_level == "quarterly":
        raise HTTPException(400, "quarterly goals cannot have a parent")
    if parent_goal_id == goal_id:
        raise HTTPException(400, "goal cannot be its own parent")
    parent = conn.execute(
        "SELECT id, level FROM goals WHERE id=?", (parent_goal_id,)
    ).fetchone()
    if not parent:
        raise HTTPException(400, "parent_goal_id not found")
    allowed = GOAL_PARENT_LEVEL.get(goal_level, ())
    if parent["level"] not in allowed:
        raise HTTPException(
            400,
            f"{goal_level} goal parent must be one of: {', '.join(allowed)}",
        )
    if parent_goal_id in collect_descendant_ids(conn, goal_id):
        raise HTTPException(400, "parent cannot be a descendant of this goal")
    return parent_goal_id


def collect_ancestor_ids(conn: sqlite3.Connection, goal_id: str) -> set:
    ids: set = set()
    gid = goal_id
    while gid:
        row = conn.execute(
            "SELECT parent_goal_id FROM goals WHERE id=?", (gid,)
        ).fetchone()
        if not row or not row["parent_goal_id"]:
            break
        pid = row["parent_goal_id"]
        if pid in ids:
            break
        ids.add(pid)
        gid = pid
    return ids


def apply_child_goal_ids(
    conn: sqlite3.Connection, goal_id: str, goal_level: str, child_goal_ids: list
) -> None:
    allowed_child_levels = GOAL_CHILD_LEVEL.get(goal_level, ())
    if not allowed_child_levels and child_goal_ids:
        raise HTTPException(400, f"{goal_level} goals cannot have child goals")
    ancestors = collect_ancestor_ids(conn, goal_id)
    now = datetime.now().isoformat()
    desired = set(child_goal_ids or [])

    current_rows = conn.execute(
        "SELECT id FROM goals WHERE parent_goal_id=?", (goal_id,)
    ).fetchall()
    current = {r["id"] for r in current_rows}

    for cid in current - desired:
        conn.execute(
            "UPDATE goals SET parent_goal_id=NULL, updated_at=? WHERE id=?",
            (now, cid),
        )

    for cid in desired:
        if cid == goal_id:
            raise HTTPException(400, "goal cannot be its own child")
        if cid in ancestors:
            raise HTTPException(400, "child cannot be an ancestor of this goal")
        child = conn.execute(
            "SELECT id, level, parent_goal_id FROM goals WHERE id=?", (cid,)
        ).fetchone()
        if not child:
            raise HTTPException(400, f"child goal not found: {cid}")
        if child["level"] not in allowed_child_levels:
            raise HTTPException(
                400,
                f"invalid child level {child['level']} for {goal_level} goal",
            )
        other_parent = child["parent_goal_id"]
        if other_parent and other_parent != goal_id and cid not in current:
            raise HTTPException(400, f"goal {cid} already has another parent")
        conn.execute(
            "UPDATE goals SET parent_goal_id=?, updated_at=? WHERE id=?",
            (goal_id, now, cid),
        )


class GoalCreate(BaseModel):
    title: str
    level: str
    parent_goal_id: Optional[str] = None
    description: str = ""
    child_goal_ids: Optional[list[str]] = None


class GoalUpdate(BaseModel):
    title: Optional[str] = None
    status: Optional[Literal["active", "done", "abandoned"]] = None
    description: Optional[str] = None
    parent_goal_id: Optional[str] = None
    child_goal_ids: Optional[list[str]] = None


@app.get("/api/goals")
def list_goals(show_completed: bool = True):
    conn = get_db()
    sql = "SELECT * FROM goals"
    if not show_completed:
        sql += " WHERE status NOT IN ('done', 'abandoned')"
    rows = conn.execute(sql + " ORDER BY level, created_at").fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/api/goals/{goal_id}")
def get_goal_tree(goal_id: str):
    conn = get_db()
    goal = conn.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
    if not goal:
        raise HTTPException(404)
    children = conn.execute(
        "SELECT * FROM goals WHERE parent_goal_id=? ORDER BY created_at", (goal_id,)
    ).fetchall()
    todos = conn.execute("SELECT * FROM todos WHERE goal_id=?", (goal_id,)).fetchall()
    conn.close()
    return {
        "goal": dict(goal),
        "children": [dict(r) for r in children],
        "todos": [dict(r) for r in todos],
    }


@app.post("/api/goals")
def create_goal(data: GoalCreate):
    if data.level not in GOAL_LEVELS:
        raise HTTPException(400, f"level must be one of: {', '.join(GOAL_LEVELS)}")
    conn = get_db()
    gid = "g" + uuid.uuid4().hex[:8]
    description = normalize_detail(data.description)
    parent_id = None
    if data.parent_goal_id:
        parent_id = validate_goal_parent(conn, gid, data.level, data.parent_goal_id)
    conn.execute(
        "INSERT INTO goals(id,title,level,parent_goal_id,description) VALUES(?,?,?,?,?)",
        (gid, data.title, data.level, parent_id, description),
    )
    if data.child_goal_ids:
        apply_child_goal_ids(conn, gid, data.level, data.child_goal_ids)
    conn.commit()
    row = conn.execute("SELECT * FROM goals WHERE id=?", (gid,)).fetchone()
    row_dict = dict(row)
    parent_goal = _memory_fetch_goal(conn, row_dict.get("parent_goal_id"))
    try:
        import memory_capture

        memory_capture.capture_goal_event(
            action="create",
            goal_id=gid,
            row=row_dict,
            channel="api",
            changed_fields=["title", "level", "parent_goal_id"],
            child_goal_ids=data.child_goal_ids or None,
            parent_goal=parent_goal,
        )
    except Exception as e:
        logger.debug("memory capture goal create skipped: %s", e)
    conn.close()
    return row_dict


@app.patch("/api/goals/{goal_id}")
def update_goal(goal_id: str, data: GoalUpdate):
    conn = get_db()
    existing = conn.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
    if not existing:
        conn.close()
        raise HTTPException(404)
    prev_row = dict(existing)
    row = prev_row
    fields = {k: v for k, v in data.dict(exclude_unset=True).items()}
    child_goal_ids = fields.pop("child_goal_ids", None)
    if "parent_goal_id" in fields:
        fields["parent_goal_id"] = validate_goal_parent(
            conn, goal_id, row["level"], fields["parent_goal_id"]
        )
    if "description" in fields:
        fields["description"] = normalize_detail(fields["description"])
    if child_goal_ids is not None:
        apply_child_goal_ids(conn, goal_id, row["level"], child_goal_ids)
    if fields:
        fields["updated_at"] = datetime.now().isoformat()
        sets = ", ".join(f"{k}=?" for k in fields)
        conn.execute(f"UPDATE goals SET {sets} WHERE id=?", (*fields.values(), goal_id))
    conn.commit()
    row = conn.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
    row_dict = dict(row)
    if fields or child_goal_ids is not None:
        try:
            import memory_capture

            changed = list(fields.keys())
            if child_goal_ids is not None:
                changed.append("child_goal_ids")
            parent_goal = _memory_fetch_goal(conn, row_dict.get("parent_goal_id"))
            memory_capture.capture_goal_event(
                action="update",
                goal_id=goal_id,
                row=row_dict,
                prev=prev_row,
                channel="api",
                changed_fields=changed,
                child_goal_ids=child_goal_ids,
                parent_goal=parent_goal,
            )
        except Exception as e:
            logger.debug("memory capture goal update skipped: %s", e)
    conn.close()
    return row_dict


@app.delete("/api/goals/{goal_id}", status_code=204)
def delete_goal(goal_id: str):
    conn = get_db()
    existing = conn.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
    if not existing:
        conn.close()
        raise HTTPException(404)
    prev_row = dict(existing)
    try:
        import memory_capture

        memory_capture.capture_goal_event(
            action="delete",
            goal_id=goal_id,
            row=prev_row,
            channel="api",
        )
    except Exception as e:
        logger.debug("memory capture goal delete skipped: %s", e)
    delete_goal_cascade(conn, goal_id)
    conn.commit()
    conn.close()


@app.get("/api/stats")
def get_stats():
    conn = get_db()
    stats = {
        "total_goals": conn.execute("SELECT COUNT(*) FROM goals").fetchone()[0],
        "active_goals": conn.execute(
            "SELECT COUNT(*) FROM goals WHERE status='active'"
        ).fetchone()[0],
        "done_goals": conn.execute(
            "SELECT COUNT(*) FROM goals WHERE status='done'"
        ).fetchone()[0],
        "abandoned_goals": conn.execute(
            "SELECT COUNT(*) FROM goals WHERE status='abandoned'"
        ).fetchone()[0],
        "quarterly": conn.execute(
            "SELECT COUNT(*) FROM goals WHERE level='quarterly'"
        ).fetchone()[0],
        "monthly": conn.execute(
            "SELECT COUNT(*) FROM goals WHERE level='monthly'"
        ).fetchone()[0],
        "short_term": conn.execute(
            "SELECT COUNT(*) FROM goals WHERE level='short_term'"
        ).fetchone()[0],
        "total_todos": conn.execute("SELECT COUNT(*) FROM todos").fetchone()[0],
        "done_todos": conn.execute(
            "SELECT COUNT(*) FROM todos WHERE stage='done'"
        ).fetchone()[0],
    }
    conn.close()
    return stats


class TodoCreate(BaseModel):
    title: str
    domain: str = "work"
    stage: str = "pending"
    priority: str = "medium"
    ddl: Optional[str] = None
    goal_id: Optional[str] = None
    note: Optional[str] = None


@app.get("/api/todos")
def list_todos(stage: Optional[str] = None, goal_id: Optional[str] = None, show_done: bool = False):
    conn = get_db()
    sql = "SELECT * FROM todos WHERE 1=1"
    params = []
    if stage:
        sql += " AND stage=?"
        params.append(stage)
    if goal_id:
        sql += " AND goal_id=?"
        params.append(goal_id)
    if not show_done:
        sql += " AND stage NOT IN ('done', 'abandoned')"
    sql += f" ORDER BY {TODO_PRIORITY_ORDER}, ddl"
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/todos")
def create_todo(data: TodoCreate):
    validate_todo_stage(data.stage)
    domain = validate_todo_domain(data.domain)
    ddl = normalize_ddl(data.ddl)
    note = normalize_detail(data.note)
    conn = get_db()
    goal_id = validate_todo_goal_id(conn, data.goal_id)
    tid = "t" + uuid.uuid4().hex[:8]
    conn.execute(
        "INSERT INTO todos(id,title,domain,stage,priority,ddl,note,goal_id) VALUES(?,?,?,?,?,?,?,?)",
        (
            tid,
            data.title,
            domain,
            data.stage,
            data.priority,
            ddl,
            note,
            goal_id,
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM todos WHERE id=?", (tid,)).fetchone()
    row_dict = dict(row)
    related_goal = _memory_fetch_goal(conn, goal_id)
    row_dict = apply_todo_feishu_sync(conn, tid, row_dict, {}, {"title": data.title, "ddl": ddl, "stage": data.stage, "note": note})
    try:
        import memory_capture

        memory_capture.capture_todo_event(
            action="create",
            todo_id=tid,
            row=row_dict,
            channel="api",
            changed_fields=["title", "stage", "goal_id"],
            related_goal=related_goal,
        )
    except Exception as e:
        logger.debug("memory capture todo create skipped: %s", e)
    conn.close()
    return row_dict


@app.patch("/api/todos/{todo_id}")
def update_todo(todo_id: str, data: dict):
    conn = get_db()
    existing = conn.execute("SELECT * FROM todos WHERE id=?", (todo_id,)).fetchone()
    if not existing:
        conn.close()
        raise HTTPException(404)
    prev_row = dict(existing)
    allowed = {"title", "stage", "priority", "domain", "ddl", "note", "goal_id"}
    fields = {k: v for k, v in data.items() if k in allowed}
    if "stage" in fields:
        fields["stage"] = validate_todo_stage(fields["stage"])
    if "domain" in fields:
        fields["domain"] = validate_todo_domain(fields["domain"])
    if "ddl" in fields:
        fields["ddl"] = normalize_ddl(fields["ddl"])
    if "note" in fields:
        fields["note"] = normalize_detail(fields["note"])
    if "goal_id" in fields:
        fields["goal_id"] = validate_todo_goal_id(conn, fields["goal_id"])
    if fields:
        fields["updated_at"] = datetime.now().isoformat()
        sets = ", ".join(f"{k}=?" for k in fields)
        conn.execute(f"UPDATE todos SET {sets} WHERE id=?", (*fields.values(), todo_id))
        conn.commit()
    row = conn.execute("SELECT * FROM todos WHERE id=?", (todo_id,)).fetchone()
    row_dict = dict(row)
    if fields:
        row_dict = apply_todo_feishu_sync(conn, todo_id, row_dict, prev_row, fields)
        try:
            import memory_capture

            related_goal = _memory_fetch_goal(conn, row_dict.get("goal_id"))
            memory_capture.capture_todo_event(
                action="update",
                todo_id=todo_id,
                row=row_dict,
                prev=prev_row,
                channel="api",
                changed_fields=list(fields.keys()),
                related_goal=related_goal,
            )
        except Exception as e:
            logger.debug("memory capture todo skipped: %s", e)
    conn.close()
    return row_dict


@app.delete("/api/todos/{todo_id}", status_code=204)
def delete_todo(todo_id: str):
    conn = get_db()
    existing = conn.execute("SELECT * FROM todos WHERE id=?", (todo_id,)).fetchone()
    if not existing:
        conn.close()
        raise HTTPException(404)
    row_dict = dict(existing)
    rel_goal = _memory_fetch_goal(conn, row_dict.get("goal_id"))
    try:
        import memory_capture

        memory_capture.capture_todo_event(
            action="delete",
            todo_id=todo_id,
            row=row_dict,
            channel="api",
            related_goal=rel_goal,
        )
    except Exception as e:
        logger.debug("memory capture todo delete skipped: %s", e)
    try:
        import feishu_client

        if feishu_client.feishu_configured():
            token = feishu_client.get_user_access_token()
            feishu_client.remove_todo_calendar_event(conn, row_dict, token)
        feishu_client.exclude_todo_from_feishu_resync(conn, row_dict)
    except Exception as e:
        logger.warning("feishu calendar delete failed for %s: %s", todo_id, e)
    conn.execute("DELETE FROM todos WHERE id=?", (todo_id,))
    conn.commit()
    conn.close()


@app.post("/api/sync/feishu-tasks")
def sync_feishu_tasks():
    try:
        import feishu_client

        if not feishu_client.feishu_configured():
            raise HTTPException(400, "Feishu user OAuth not configured")
        token = feishu_client.get_user_access_token()
        conn = get_db()
        stats = feishu_client.sync_feishu_task_to_board(conn, token)
        conn.close()
        return stats
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e)) from e


@app.post("/api/sync/feishu-calendar")
def sync_feishu_calendar():
    try:
        import feishu_client

        if not feishu_client.feishu_configured():
            raise HTTPException(400, "Feishu user OAuth not configured")
        token = feishu_client.get_user_access_token()
        conn = get_db()
        stats = feishu_client.sync_feishu_calendar_to_board(conn, token)
        conn.close()
        return stats
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e)) from e


class CommunicationUpdate(BaseModel):
    read_status: Optional[Literal["read", "unread"]] = None
    reply_status: Optional[Literal["replied", "unreplied"]] = None
    purpose: Optional[Literal["notify", "task", "consult", "unclassified", "marketing"]] = None
    is_high_priority: Optional[bool] = None
    audit_status: Optional[Literal["none", "pending", "approved", "rejected", "sent"]] = None
    audit_note: Optional[str] = None
    auto_reply_draft: Optional[str] = None
    reply_body: Optional[str] = None
    reply_is_auto: Optional[bool] = None
    todo_id: Optional[str] = None
    goal_id: Optional[str] = None
    board_visible: Optional[bool] = None


class ChatMuteUpdate(BaseModel):
    muted: bool
    chat_name: Optional[str] = None


@app.get("/api/communications/auto-reply/config")
def get_auto_reply_config():
    """Read-only auto-reply policy (reserved — not editable via API yet)."""
    try:
        import communication_auto_reply

        return communication_auto_reply.get_auto_reply_config()
    except Exception as e:
        raise HTTPException(500, str(e)) from e


@app.get("/api/communications/tab-stats")
def communications_tab_stats():
    """Unread counts per main communication tab (for badges / red dots)."""
    conn = get_db()
    cutoff = default_communications_cutoff()
    out: dict = {}
    for conv in COMM_CONV_TYPES:
        row = conn.execute(
            """
            SELECT COUNT(*) AS unread, MAX(received_at) AS latest_at
            FROM communications
            WHERE board_visible=1
              AND (channel IS NULL OR channel='feishu')
              AND conv_type=?
              AND read_status='unread'
            """,
            (conv,),
        ).fetchone()
        out[conv] = {"unread": int(row["unread"] or 0), "latest_at": row["latest_at"] or ""}
    row = conn.execute(
        """
        SELECT COUNT(*) AS unread, MAX(received_at) AS latest_at
        FROM communications
        WHERE board_visible=1 AND channel='email'
          AND COALESCE(in_spam, 0)=0 AND COALESCE(to_me, 1)=1
          AND read_status='unread' AND reply_status='unreplied'
          AND received_at >= ?
        """,
        (cutoff,),
    ).fetchone()
    out["email"] = {"unread": int(row["unread"] or 0), "latest_at": row["latest_at"] or ""}
    conn.close()
    return out


@app.get("/api/communications")
def list_communications(
    conv_type: Optional[str] = None,
    purpose: Optional[str] = None,
    channel: Optional[str] = None,
    audit_status: Optional[str] = None,
    audit_queue: bool = False,
    default_view: bool = True,
    include_hidden: bool = False,
    email_inbox: bool = False,
):
    conn = get_db()
    sql = "SELECT * FROM communications WHERE 1=1"
    params = []
    if not include_hidden:
        sql += " AND board_visible=1"
    if email_inbox:
        cutoff = default_communications_cutoff()
        sql += (
            " AND channel='email' AND in_spam=0 AND to_me=1"
            " AND read_status='unread' AND reply_status='unreplied'"
            " AND received_at >= ?"
        )
        params.append(cutoff)
    elif channel:
        sql += " AND channel=?"
        params.append(channel)
    else:
        sql += " AND (channel IS NULL OR channel='feishu')"
    if audit_queue:
        sql += " AND audit_status='pending'"
    elif audit_status:
        if audit_status not in COMM_AUDIT_STATUSES:
            conn.close()
            raise HTTPException(
                400, f"audit_status must be one of: {', '.join(COMM_AUDIT_STATUSES)}"
            )
        sql += " AND audit_status=?"
        params.append(audit_status)
    if conv_type:
        if conv_type not in COMM_CONV_TYPES:
            conn.close()
            raise HTTPException(400, f"conv_type must be one of: {', '.join(COMM_CONV_TYPES)}")
        sql += " AND conv_type=?"
        params.append(conv_type)
    if purpose:
        if purpose not in COMM_PURPOSES:
            conn.close()
            raise HTTPException(400, f"purpose must be one of: {', '.join(COMM_PURPOSES)}")
        sql += " AND purpose=?"
        params.append(purpose)
    if default_view and not audit_queue and not email_inbox:
        cutoff = default_communications_cutoff()
        sql += (
            " AND (received_at >= ? OR read_status='unread' "
            "OR reply_status='unreplied' OR audit_status='pending')"
        )
        params.append(cutoff)
    sql += " ORDER BY received_at DESC"
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.patch("/api/communications/{comm_id}")
def update_communication(comm_id: str, data: CommunicationUpdate):
    conn = get_db()
    existing = conn.execute(
        "SELECT * FROM communications WHERE id=?", (comm_id,)
    ).fetchone()
    if not existing:
        conn.close()
        raise HTTPException(404)
    row = dict(existing)
    fields = data.dict(exclude_unset=True)
    # reply_status is objective (sync / actual reply / audit) — never accept from client.
    fields.pop("reply_status", None)
    if "read_status" in fields and fields["read_status"] not in COMM_READ_STATUSES:
        conn.close()
        raise HTTPException(400, "invalid read_status")

    channel = (row.get("channel") or "feishu").strip()
    if "read_status" in fields and channel == "feishu":
        conn.close()
        raise HTTPException(
            400,
            "飞书消息已读状态无法从看板同步至飞书客户端，请在飞书 App 中阅读或使用「移出看板」",
        )
    if "read_status" in fields and channel == "email":
        try:
            import email_client

            sync_result = email_client.push_email_read_status(
                row.get("external_message_id") or "",
                fields["read_status"] == "read",
                mailbox_address=row.get("mailbox_address") or "",
                mailbox_provider=row.get("mailbox_provider") or "",
            )
            if sync_result.get("ok"):
                fields["read_sync_status"] = "synced"
                fields["read_sync_error"] = ""
            else:
                fields["read_sync_status"] = "failed"
                fields["read_sync_error"] = (sync_result.get("error") or "未知错误")[:500]
            fields["read_synced_at"] = datetime.now().isoformat()
        except Exception as e:
            fields["read_sync_status"] = "failed"
            fields["read_sync_error"] = str(e)[:500]
            fields["read_synced_at"] = datetime.now().isoformat()

    if "reply_status" in fields and fields["reply_status"] not in COMM_REPLY_STATUSES:
        conn.close()
        raise HTTPException(400, "invalid reply_status")
    if "purpose" in fields and fields["purpose"] not in COMM_PURPOSES:
        conn.close()
        raise HTTPException(400, "invalid purpose")
    if "audit_status" in fields and fields["audit_status"] not in COMM_AUDIT_STATUSES:
        conn.close()
        raise HTTPException(400, "invalid audit_status")
    if "audit_note" in fields:
        fields["audit_note"] = (fields["audit_note"] or "")[:500]
    if "auto_reply_draft" in fields:
        fields["auto_reply_draft"] = (fields["auto_reply_draft"] or "")[:2000]
    if "reply_body" in fields:
        fields["reply_body"] = (fields["reply_body"] or "")[:2000]
    if "reply_is_auto" in fields:
        fields["reply_is_auto"] = 1 if fields["reply_is_auto"] else 0

    audit_decision = fields.get("audit_status")
    if audit_decision in ("approved", "sent"):
        draft = fields.get("auto_reply_draft") or row.get("auto_reply_draft") or ""
        existing_reply = fields.get("reply_body") or row.get("reply_body") or ""
        if draft and not str(existing_reply).strip():
            fields["reply_body"] = draft[:2000]
            fields["reply_is_auto"] = 1
        if "reply_status" not in fields:
            fields["reply_status"] = "replied"

    if fields.get("reply_status") == "replied" and fields.get("reply_body"):
        pass  # keep explicit body
    elif fields.get("reply_status") == "unreplied":
        if "reply_body" not in fields:
            fields["reply_body"] = ""
        if "reply_is_auto" not in fields:
            fields["reply_is_auto"] = 0

    # 手动已回复 ⇒ 必已读；仅自动回复可保留未读+已回复
    merged_reply = fields.get("reply_status", row.get("reply_status"))
    merged_auto = bool(
        fields["reply_is_auto"]
        if "reply_is_auto" in fields
        else row.get("reply_is_auto")
    )
    if merged_reply == "replied" and not merged_auto:
        fields["read_status"] = "read"
    if fields.get("read_status") == "unread" and merged_reply == "replied" and not merged_auto:
        fields["read_status"] = "read"

    if "todo_id" in fields:
        tid = fields.get("todo_id") or None
        if tid and not conn.execute("SELECT 1 FROM todos WHERE id=?", (tid,)).fetchone():
            conn.close()
            raise HTTPException(400, "todo_id not found")
        fields["todo_id"] = tid
        if tid:
            fields["goal_id"] = None
    if "goal_id" in fields and "todo_id" not in fields:
        gid = fields.get("goal_id") or None
        if gid and not conn.execute("SELECT 1 FROM goals WHERE id=?", (gid,)).fetchone():
            conn.close()
            raise HTTPException(400, "goal_id not found")
        fields["goal_id"] = gid

    if "board_visible" in fields:
        visible = bool(fields.pop("board_visible"))
        fields["board_visible"] = 1 if visible else 0
        if not visible:
            fields["hidden_reason"] = "user_dismiss"
        elif row.get("hidden_reason") == "user_dismiss":
            fields["hidden_reason"] = ""

    if "is_high_priority" in fields:
        is_high = 1 if fields.pop("is_high_priority") else 0
        fields["is_high_priority"] = is_high
        try:
            import feishu_im_client

            fields["conv_type"] = feishu_im_client.derive_conv_type(
                row.get("chat_mode") or "group",
                bool(is_high),
                row.get("chat_name") or "",
                row.get("sender_type") or "user",
                row.get("sender_name") or "",
            )
        except Exception:
            fields["conv_type"] = "high_priority_p2p" if is_high else row.get("conv_type")

    if fields:
        fields["updated_at"] = datetime.now().isoformat()
        sets = ", ".join(f"{k}=?" for k in fields)
        conn.execute(
            f"UPDATE communications SET {sets} WHERE id=?",
            (*fields.values(), comm_id),
        )
        conn.commit()
    row = conn.execute("SELECT * FROM communications WHERE id=?", (comm_id,)).fetchone()
    row_dict = dict(row)
    if fields:
        try:
            import memory_capture

            if any(k in fields for k in ("todo_id", "goal_id")):
                link_domain = (
                    "email"
                    if (row_dict.get("channel") or "") == "email"
                    else "comm"
                )
                rel_todo = _memory_fetch_todo(conn, row_dict.get("todo_id"))
                rel_goal = _memory_fetch_goal(
                    conn,
                    row_dict.get("goal_id")
                    or (rel_todo or {}).get("goal_id"),
                )
                memory_capture.capture_entity_link(
                    domain=link_domain,
                    entity_id=comm_id,
                    entity_label=(
                        row_dict.get("title")
                        or row_dict.get("chat_name")
                        or row_dict.get("sender_name")
                        or comm_id
                    ),
                    todo_id=row_dict.get("todo_id"),
                    goal_id=row_dict.get("goal_id"),
                    prev_todo=row.get("todo_id"),
                    prev_goal=row.get("goal_id"),
                    channel=row_dict.get("channel") or "api",
                    related_todo=rel_todo,
                    related_goal=rel_goal,
                )
            if any(
                k in fields
                for k in ("audit_status", "auto_reply_draft", "reply_body", "read_status")
            ):
                memory_capture.capture_comm_update(
                    comm_id=comm_id,
                    chat_label=(
                        row_dict.get("chat_name")
                        or row_dict.get("sender_name")
                        or comm_id
                    ),
                    channel=row_dict.get("channel") or "api",
                    audit_status=row_dict.get("audit_status") or "",
                    reply_status=row_dict.get("reply_status") or "",
                    is_auto=bool(row_dict.get("reply_is_auto")),
                    read_status=row_dict.get("read_status") or "",
                    changed=list(fields.keys()),
                    comm_row=row_dict,
                )
        except Exception as e:
            logger.debug("memory capture comm patch skipped: %s", e)
    conn.close()
    return row_dict


@app.get("/api/communications/chat-settings")
def list_chat_settings():
    import communication_visibility

    conn = get_db()
    communication_visibility.ensure_chat_settings_table(conn)
    rows = conn.execute(
        "SELECT * FROM communication_chat_settings ORDER BY updated_at DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.patch("/api/communications/chat-settings/{chat_id}")
def update_chat_mute(chat_id: str, data: ChatMuteUpdate):
    import communication_visibility

    conn = get_db()
    communication_visibility.set_chat_muted(
        conn, chat_id, data.chat_name or "", data.muted
    )
    stats = communication_visibility.recompute_all_visibility(conn)
    conn.close()
    return {"chat_id": chat_id, "muted": data.muted, "visibility": stats}


@app.post("/api/communications/recompute-visibility")
def recompute_visibility():
    import communication_visibility

    conn = get_db()
    stats = communication_visibility.recompute_all_visibility(conn)
    conn.close()
    return stats


class IntelPatch(BaseModel):
    read_status: Optional[Literal["read", "unread"]] = None
    is_focus: Optional[bool] = None
    todo_id: Optional[str] = None
    goal_id: Optional[str] = None
    title: Optional[str] = None
    summary: Optional[str] = None
    tier: Optional[Literal["work", "company", "life"]] = None


class CommPromoteIntel(BaseModel):
    tier: Literal["work", "company", "life"] = "company"


@app.post("/api/communications/{comm_id}/promote-intel")
def promote_communication_to_intel(comm_id: str, data: CommPromoteIntel = CommPromoteIntel()):
    import intel_client

    conn = get_db()
    try:
        comm_row = conn.execute(
            "SELECT * FROM communications WHERE id=?", (comm_id,)
        ).fetchone()
        result = intel_client.promote_communication_to_intel(
            conn, comm_id, tier=data.tier
        )
    except LookupError:
        conn.close()
        raise HTTPException(404, "Communication not found") from None
    comm = dict(comm_row) if comm_row else {}
    item = result.get("item") if isinstance(result, dict) else {}
    intel_id = (item.get("id") or "") if isinstance(item, dict) else ""
    rel_todo = _memory_fetch_todo(conn, comm.get("todo_id")) if intel_id else None
    rel_goal = _memory_fetch_goal(
        conn, comm.get("goal_id") or (rel_todo or {}).get("goal_id")
    ) if intel_id else None
    conn.close()
    try:
        import memory_capture

        if result.get("created") and isinstance(item, dict) and item.get("id"):
            memory_capture.capture_intel_promote_from_comm(
                comm_row=comm,
                intel_row=item,
                related_todo=rel_todo,
                related_goal=rel_goal,
            )
        if result.get("created") and intel_id and (comm.get("todo_id") or comm.get("goal_id")):
            link_domain = (
                "email" if (comm.get("channel") or "") == "email" else "comm"
            )
            memory_capture.capture_entity_link(
                domain=link_domain,
                entity_id=intel_id,
                entity_label=item.get("title") or intel_id,
                todo_id=comm.get("todo_id"),
                goal_id=comm.get("goal_id"),
                channel="promote_intel",
                related_todo=rel_todo,
                related_goal=rel_goal,
                extra={"intel_id": intel_id, "comm_id": comm_id},
            )
    except Exception as e:
        logger.debug("memory capture promote comm skipped: %s", e)
    return result


@app.get("/api/intel/stats")
def intel_stats():
    import intel_client

    conn = get_db()
    stats = intel_client.intel_tab_stats(conn)
    conn.close()
    return stats


@app.get("/api/intel")
def list_intel(
    tier: str = "",
    read_status: str = "",
    focus: bool = False,
    view: str = "default",
):
    import intel_client

    conn = get_db()
    items = intel_client.list_intel_items(
        conn,
        tier=tier.strip(),
        read_status=read_status.strip(),
        focus_only=focus,
        view=view.strip() or "default",
    )
    conn.close()
    return items


@app.patch("/api/intel/{item_id}")
def patch_intel(item_id: str, data: IntelPatch):
    import intel_client
    import memory_capture

    patch_data = data.model_dump(exclude_unset=True)
    conn = get_db()
    prev = None
    if any(k in patch_data for k in ("read_status", "todo_id", "goal_id")):
        prev = intel_client.get_intel_item(conn, item_id)
    row = intel_client.patch_intel_item(conn, item_id, patch_data)
    if not row:
        conn.close()
        raise HTTPException(404, "Intel item not found")
    if prev:
        try:
            if patch_data.get("read_status") is not None:
                prev_status = prev.get("read_status")
                new_status = row.get("read_status")
                if prev_status != new_status:
                    memory_capture.capture_intel_read(
                        item_id=item_id,
                        title=row.get("title") or item_id,
                        prev_status=prev_status,
                        new_status=new_status,
                        tier=row.get("tier") or "",
                        intel_row=row,
                    )
            if any(k in patch_data for k in ("todo_id", "goal_id")):
                rel_todo = _memory_fetch_todo(conn, row.get("todo_id"))
                rel_goal = _memory_fetch_goal(
                    conn, row.get("goal_id") or (rel_todo or {}).get("goal_id")
                )
                memory_capture.capture_entity_link(
                    domain="intel",
                    entity_id=item_id,
                    entity_label=row.get("title") or item_id,
                    todo_id=row.get("todo_id"),
                    goal_id=row.get("goal_id"),
                    prev_todo=prev.get("todo_id"),
                    prev_goal=prev.get("goal_id"),
                    channel="api",
                    related_todo=rel_todo,
                    related_goal=rel_goal,
                    extra={"intel_id": item_id},
                )
        except Exception as e:
            logger.debug("memory capture intel patch skipped: %s", e)
    conn.close()
    return row


class IntelBatchBody(BaseModel):
    items: list[dict] = []
    dry_run: bool = False
    user_focus: list[str] = []


class IntelSourceBody(BaseModel):
    id: str
    tier: str = "work"
    source_type: str = "manual"
    name: str = ""
    config: dict = {}
    enabled: bool = True


class MemoryCaptureBody(BaseModel):
    domain: str
    action: str
    entity_id: str
    user_content: str
    assistant_content: str = ""
    metadata: dict = {}


def _require_intel_internal(request: Request) -> None:
    import intel_internal

    if not intel_internal.token_configured():
        raise HTTPException(503, "INTEL_API_TOKEN not configured")
    if not intel_internal.verify_token(request.headers.get(intel_internal.INTEL_TOKEN_HEADER)):
        raise HTTPException(403, "Invalid intel API token")


def _require_hermes_agent_internal(request: Request) -> None:
    import hermes_agent_internal

    if not hermes_agent_internal.token_configured():
        raise HTTPException(503, "HERMES_AGENT_API_TOKEN not configured")
    if not hermes_agent_internal.verify_token(
        request.headers.get(hermes_agent_internal.HERMES_AGENT_TOKEN_HEADER)
    ):
        raise HTTPException(403, "Invalid Hermes agent API token")


@app.post("/api/internal/memory/capture")
def internal_memory_capture(request: Request, body: MemoryCaptureBody):
    import memory_capture

    _require_intel_internal(request)
    memory_capture.capture_from_envelope(body.model_dump())
    return {"ok": True, "queued": memory_capture.is_enabled()}


@app.get("/api/internal/agent/knowledge/search")
def agent_internal_knowledge_search(
    request: Request,
    q: str = "",
    source_type: str = "",
    category: str = "",
    page: int = 1,
    page_size: int = 10,
    limit: int = 0,
):
    _require_hermes_agent_internal(request)
    import knowledge_client

    conn = get_db()
    result = knowledge_client.search_kb_items(
        conn,
        q.strip(),
        page=max(page, 1),
        page_size=page_size,
        limit=limit,
        source_type=source_type.strip(),
        category=category.strip(),
    )
    conn.close()
    return result


@app.get("/api/internal/agent/todos")
def agent_internal_list_todos(
    request: Request,
    stage: Optional[str] = None,
    goal_id: Optional[str] = None,
    show_done: bool = False,
):
    _require_hermes_agent_internal(request)
    return list_todos(stage=stage, goal_id=goal_id, show_done=show_done)


@app.get("/api/internal/agent/todos/{todo_id}")
def agent_internal_get_todo(request: Request, todo_id: str):
    _require_hermes_agent_internal(request)
    conn = get_db()
    row = conn.execute("SELECT * FROM todos WHERE id=?", (todo_id,)).fetchone()
    conn.close()
    if not row:
        raise HTTPException(404, "Todo not found")
    return dict(row)


@app.get("/api/internal/agent/goals/{goal_id}")
def agent_internal_get_goal(request: Request, goal_id: str):
    _require_hermes_agent_internal(request)
    return get_goal_tree(goal_id)


@app.get("/api/internal/agent/intel")
def agent_internal_list_intel(
    request: Request,
    tier: str = "",
    read_status: str = "",
    focus: bool = False,
    view: str = "default",
):
    _require_hermes_agent_internal(request)
    return list_intel(tier=tier, read_status=read_status, focus=focus, view=view)


@app.get("/api/internal/agent/communications")
def agent_internal_list_communications(
    request: Request,
    auto_reply: bool = False,
    audit_status: Optional[str] = None,
    limit: int = 5,
):
    _require_hermes_agent_internal(request)
    conn = get_db()
    sql = "SELECT * FROM communications WHERE board_visible=1"
    params: list = []
    if auto_reply:
        sql += " AND COALESCE(reply_is_auto, 0) = 1"
    if audit_status:
        sql += " AND audit_status=?"
        params.append(audit_status)
    sql += " ORDER BY received_at DESC LIMIT ?"
    params.append(max(1, min(limit, 20)))
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.get("/api/internal/intel/focus-areas")
def intel_internal_focus_areas(request: Request):
    import intel_api

    _require_intel_internal(request)
    return intel_api.get_focus_areas_registry()


@app.get("/api/internal/intel/context")
def intel_internal_context(request: Request):
    import intel_api

    _require_intel_internal(request)
    conn = get_db()
    try:
        return intel_api.get_sync_context(conn)
    finally:
        conn.close()


@app.post("/api/internal/intel/purge")
def intel_internal_purge(request: Request):
    import intel_api

    _require_intel_internal(request)
    conn = get_db()
    try:
        return intel_api.purge_expired(conn)
    finally:
        conn.close()


@app.post("/api/internal/intel/items/batch")
def intel_internal_batch(request: Request, body: IntelBatchBody):
    import intel_api
    import memory_capture

    _require_intel_internal(request)
    conn = get_db()
    try:
        focus = body.user_focus or None
        result = intel_api.batch_import_items(
            conn, body.items or [], dry_run=body.dry_run, user_focus=focus
        )
        if not body.dry_run and (
            result.get("created") or result.get("updated")
        ):
            batch_id = f"batch-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
            sample_items = [
                it for it in (body.items or [])[:5] if isinstance(it, dict)
            ]
            titles = [
                str(it.get("title") or "")[:60] for it in sample_items
            ]
            memory_capture.capture_intel_sync_batch(
                batch_id=batch_id,
                total=len(body.items or []),
                created=result.get("created") or 0,
                updated=result.get("updated") or 0,
                rejected=result.get("rejected") or 0,
                sample_titles=titles,
                sample_items=sample_items,
            )
            for it in body.items or []:
                if not isinstance(it, dict):
                    continue
                if not (it.get("todo_id") or it.get("goal_id")):
                    continue
                ext = str(it.get("external_id") or it.get("title") or "item")[:80]
                rel_todo = _memory_fetch_todo(conn, it.get("todo_id"))
                rel_goal = _memory_fetch_goal(
                    conn, it.get("goal_id") or (rel_todo or {}).get("goal_id")
                )
                memory_capture.capture_entity_link(
                    domain="intel",
                    entity_id=ext,
                    entity_label=str(it.get("title") or ext),
                    todo_id=it.get("todo_id"),
                    goal_id=it.get("goal_id"),
                    channel="intel_sync",
                    related_todo=rel_todo,
                    related_goal=rel_goal,
                    extra={"external_id": it.get("external_id")},
                )
        return result
    finally:
        conn.close()


@app.get("/api/internal/intel/sources")
def intel_internal_list_sources(request: Request, enabled_only: bool = True):
    import intel_api

    _require_intel_internal(request)
    conn = get_db()
    try:
        return {"sources": intel_api.list_sources(conn, enabled_only=enabled_only)}
    finally:
        conn.close()


@app.post("/api/internal/intel/sources")
def intel_internal_upsert_source(request: Request, body: IntelSourceBody):
    import intel_api

    _require_intel_internal(request)
    conn = get_db()
    try:
        return intel_api.upsert_source(conn, body.model_dump())
    finally:
        conn.close()


@app.post("/api/internal/intel/sources/seed")
def intel_internal_seed_sources(request: Request):
    import intel_api

    _require_intel_internal(request)
    conn = get_db()
    try:
        return intel_api.seed_sources(conn)
    finally:
        conn.close()


@app.post("/api/sync/intel")
def sync_intel():
    try:
        import intel_client
        import memory_capture

        conn = get_db()
        stats = intel_client.sync_intel_sources(conn)
        if (stats.get("created") or stats.get("updated")) and not stats.get("dry_run"):
            recent = conn.execute(
                "SELECT * FROM intel_items ORDER BY updated_at DESC LIMIT 5"
            ).fetchall()
            sample_items = [dict(r) for r in recent]
            memory_capture.capture_intel_sync_batch(
                batch_id=f"sync-{datetime.now().strftime('%Y%m%d-%H%M%S')}",
                total=(stats.get("created") or 0) + (stats.get("updated") or 0),
                created=stats.get("created") or 0,
                updated=stats.get("updated") or 0,
                rejected=stats.get("rejected") or 0,
                sample_titles=[
                    str(it.get("title") or "")[:60] for it in sample_items
                ],
                sample_items=sample_items,
            )
        conn.close()
        return stats
    except Exception as e:
        raise HTTPException(500, str(e)) from e


class KnowledgeCreate(BaseModel):
    title: str
    url: str = ""
    description: str = ""
    tags: list[str] = []
    source_type: Literal["intel", "output", "shared", "manual", "feishu_doc"] = "manual"
    doc_type: Literal["doc", "sheet", "wiki", "link", "note", "video", "image"] = "link"
    author: str = ""
    todo_id: str = ""
    goal_id: str = ""
    published_at: str = ""


class KnowledgePatch(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    url: Optional[str] = None
    tags: Optional[list[str]] = None
    todo_id: Optional[str] = None
    goal_id: Optional[str] = None
    author: Optional[str] = None
    doc_type: Optional[Literal["doc", "sheet", "wiki", "link", "note", "video", "image"]] = None
    link_confidence: Optional[Literal["high", "medium", "low", "none"]] = None


@app.get("/api/knowledge/stats")
def knowledge_stats():
    import knowledge_client

    conn = get_db()
    stats = knowledge_client.kb_stats(conn)
    conn.close()
    return stats


@app.get("/api/knowledge/search")
def search_knowledge(
    q: str = "",
    source_type: str = "",
    category: str = "",
    page: int = 1,
    page_size: int = 10,
    limit: int = 0,
):
    import knowledge_client

    conn = get_db()
    result = knowledge_client.search_kb_items(
        conn,
        q.strip(),
        page=max(page, 1),
        page_size=page_size,
        limit=limit,
        source_type=source_type.strip(),
        category=category.strip(),
    )
    conn.close()
    return result


@app.get("/api/knowledge")
def list_knowledge(
    source_type: str = "",
    category: str = "",
    page: int = 1,
    page_size: int = 10,
    limit: int = 0,
    grouped: bool = False,
    per_category: int = 4,
):
    import knowledge_client

    conn = get_db()
    if grouped and not category.strip() and not source_type.strip():
        result = knowledge_client.list_kb_items_grouped(
            conn, per_category=max(1, min(per_category, 50))
        )
        conn.close()
        return result
    if limit > 0 and page == 1 and page_size == 10 and not category:
        items = knowledge_client.list_kb_items(
            conn,
            source_type=source_type.strip(),
            limit=min(max(limit, 1), 500),
        )
        conn.close()
        return items
    result = knowledge_client.list_kb_items(
        conn,
        source_type=source_type.strip(),
        category=category.strip(),
        page=max(page, 1),
        page_size=page_size,
    )
    conn.close()
    return result


@app.post("/api/knowledge")
def create_knowledge(data: KnowledgeCreate):
    import knowledge_client
    import memory_capture

    conn = get_db()
    item = knowledge_client.upsert_kb_item(conn, data.model_dump(), index=True)
    if item and (data.todo_id or data.goal_id):
        try:
            rel_todo = _memory_fetch_todo(conn, data.todo_id)
            rel_goal = _memory_fetch_goal(
                conn, data.goal_id or (rel_todo or {}).get("goal_id")
            )
            memory_capture.capture_entity_link(
                domain="kb",
                entity_id=item.get("id") or "",
                entity_label=item.get("title") or "",
                todo_id=data.todo_id,
                goal_id=data.goal_id,
                channel="api",
                related_todo=rel_todo,
                related_goal=rel_goal,
                extra={"kb_id": item.get("id")},
            )
        except Exception as e:
            logger.debug("memory capture kb create link skipped: %s", e)
    conn.close()
    return item


@app.patch("/api/knowledge/{item_id}")
def patch_knowledge(item_id: str, data: KnowledgePatch):
    import knowledge_client
    import memory_capture

    patch_data = data.model_dump(exclude_unset=True)
    conn = get_db()
    prev = None
    if any(k in patch_data for k in ("todo_id", "goal_id")):
        prev = knowledge_client.get_kb_item(conn, item_id)
    row = knowledge_client.patch_kb_item(conn, item_id, patch_data)
    if not row:
        conn.close()
        raise HTTPException(404, "Knowledge item not found")
    if prev and any(k in patch_data for k in ("todo_id", "goal_id")):
        try:
            rel_todo = _memory_fetch_todo(conn, row.get("todo_id"))
            rel_goal = _memory_fetch_goal(
                conn, row.get("goal_id") or (rel_todo or {}).get("goal_id")
            )
            memory_capture.capture_entity_link(
                domain="kb",
                entity_id=item_id,
                entity_label=row.get("title") or item_id,
                todo_id=row.get("todo_id"),
                goal_id=row.get("goal_id"),
                prev_todo=prev.get("todo_id"),
                prev_goal=prev.get("goal_id"),
                channel="api",
                related_todo=rel_todo,
                related_goal=rel_goal,
                extra={"kb_id": item_id},
            )
        except Exception as e:
            logger.debug("memory capture kb patch link skipped: %s", e)
    conn.close()
    return row


@app.delete("/api/knowledge/{item_id}")
def delete_knowledge(item_id: str):
    import knowledge_client

    conn = get_db()
    ok = knowledge_client.delete_kb_item(conn, item_id)
    conn.close()
    if not ok:
        raise HTTPException(404, "Knowledge item not found")
    return {"ok": True}


@app.post("/api/knowledge/{item_id}/reindex")
def reindex_knowledge(item_id: str):
    import knowledge_client

    conn = get_db()
    try:
        item = knowledge_client.enrich_kb_item(conn, item_id, reindex=True)
    except LookupError:
        conn.close()
        raise HTTPException(404, "Knowledge item not found") from None
    conn.close()
    return item


@app.get("/api/intel/{intel_id}/knowledge-link")
def intel_knowledge_link(intel_id: str):
    import knowledge_client

    conn = get_db()
    result = knowledge_client.get_intel_kb_link(conn, intel_id)
    conn.close()
    return result


class PromoteIntelKbBody(BaseModel):
    destination: Literal["local", "feishu_doc"] = "local"
    folder_token: str = ""


@app.post("/api/intel/{intel_id}/promote-knowledge")
def promote_intel_to_knowledge(intel_id: str, data: PromoteIntelKbBody | None = None):
    import feishu_client
    import knowledge_client

    body = data or PromoteIntelKbBody()
    feishu_token = ""
    if body.destination == "feishu_doc":
        if not feishu_client.feishu_configured():
            raise HTTPException(400, "Feishu user OAuth not configured")
        try:
            feishu_token = feishu_client.get_user_access_token()
        except Exception as e:
            raise HTTPException(400, f"Feishu auth failed: {e}") from e

    conn = get_db()
    intel_row = None
    try:
        import intel_client

        intel_row = intel_client.get_intel_item(conn, intel_id)
        result = knowledge_client.promote_intel_to_kb(
            conn,
            intel_id,
            destination=body.destination,
            folder_token=body.folder_token.strip(),
            feishu_user_token=feishu_token,
        )
    except LookupError:
        conn.close()
        raise HTTPException(404, "Intel item not found") from None
    except ValueError as e:
        conn.close()
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        conn.close()
        raise HTTPException(500, str(e)) from e
    kb_item = result.get("item") if isinstance(result, dict) else {}
    rel_todo = (
        _memory_fetch_todo(conn, intel_row.get("todo_id")) if intel_row else None
    )
    rel_goal = (
        _memory_fetch_goal(
            conn, intel_row.get("goal_id") or (rel_todo or {}).get("goal_id")
        )
        if intel_row
        else None
    )
    conn.close()
    try:
        import memory_capture

        memory_capture.capture_kb_promote(
            intel_id=intel_id,
            destination=body.destination,
            intel_row=intel_row,
            kb_row=kb_item if isinstance(kb_item, dict) else None,
            created=bool(result.get("created")) if isinstance(result, dict) else True,
            intel_removed=bool(result.get("intel_removed")) if isinstance(result, dict) else False,
            display_category_label=str(result.get("display_category_label") or "") if isinstance(result, dict) else "",
            feishu_export=result.get("feishu_export") if isinstance(result, dict) else None,
            related_todo=rel_todo,
            related_goal=rel_goal,
        )
    except Exception as e:
        logger.debug("memory capture kb promote skipped: %s", e)
    return result


class FeishuExportBody(BaseModel):
    folder_token: str = ""


@app.post("/api/sync/feishu-docs")
def sync_feishu_docs(reconcile: bool = False, wait: bool = False):
    import sync_runner

    try:
        if wait:
            status = sync_runner.run_feishu_docs_sync_blocking(DB, reconcile=reconcile)
            if status.get("error"):
                if "not configured" in (status.get("error") or "").lower():
                    raise HTTPException(400, status["error"])
                raise HTTPException(500, status["error"])
            return status.get("result") or status
        return sync_runner.start_feishu_docs_sync(DB, reconcile=reconcile)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e)) from e


@app.get("/api/feishu/docs/folders")
def feishu_doc_folders(parent_token: str = ""):
    import feishu_client
    import feishu_doc_client

    if not feishu_client.feishu_configured():
        raise HTTPException(400, "Feishu user OAuth not configured")
    try:
        token = feishu_client.get_user_access_token()
        return feishu_doc_client.list_feishu_folders(token, parent_token=parent_token.strip())
    except Exception as e:
        raise HTTPException(500, str(e)) from e


@app.post("/api/knowledge/{item_id}/export-feishu")
def export_knowledge_to_feishu(item_id: str, data: FeishuExportBody):
    import feishu_client
    import feishu_doc_client

    if not feishu_client.feishu_configured():
        raise HTTPException(400, "Feishu user OAuth not configured")
    conn = get_db()
    try:
        token = feishu_client.get_user_access_token()
        result = feishu_doc_client.export_kb_to_feishu(
            conn, token, item_id, data.folder_token.strip()
        )
    except LookupError:
        conn.close()
        raise HTTPException(404, "Knowledge item not found") from None
    except ValueError as e:
        conn.close()
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        conn.close()
        raise HTTPException(500, str(e)) from e
    conn.close()
    return result


@app.post("/api/webhooks/feishu/events")
async def feishu_event_webhook(request: Request):
    """Feishu 事件订阅回调（IM / 日历等）。无需看板登录；支持加密 payload。"""
    import feishu_events

    try:
        body = await request.json()
    except Exception as e:
        raise HTTPException(400, f"invalid json: {e}") from e
    if not feishu_events.try_decrypt_import():
        raise HTTPException(500, "FEISHU_ENCRYPT_KEY requires cryptography package")
    try:
        payload = feishu_events.parse_request_body(body)
        result = feishu_events.handle_webhook_payload(payload)
        if result.get("error"):
            raise HTTPException(403, result["error"])
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("feishu webhook failed")
        raise HTTPException(500, str(e)) from e


@app.get("/api/sync/status")
def sync_status(channel: str = ""):
    import sync_runner

    ch = (channel or "").strip().lower()
    if ch in ("email", "feishu_im", "feishu-im"):
        key = "feishu_im" if ch.startswith("feishu") else "email"
        return sync_runner.get_status(key)
    return {
        "email": sync_runner.get_status("email"),
        "feishu_im": sync_runner.get_status("feishu_im"),
    }


class EmailRelayBody(BaseModel):
    records: list[dict] = []


def _require_email_relay(request: Request) -> None:
    import email_relay

    if not email_relay.relay_token_configured():
        raise HTTPException(503, "EMAIL_RELAY_TOKEN not configured")
    if not email_relay.verify_relay_token(request.headers.get("X-Email-Relay-Token")):
        raise HTTPException(403, "Invalid relay token")


@app.get("/api/internal/email-relay/known-ids")
def email_relay_known_ids(
    request: Request,
    mailbox: str = "",
    provider: str = "gmail",
):
    import email_relay

    _require_email_relay(request)
    conn = get_db()
    try:
        ids = email_relay.known_message_ids(
            conn, mailbox_address=mailbox, provider=provider
        )
        return {"ids": ids, "count": len(ids)}
    finally:
        conn.close()


@app.post("/api/internal/email-relay")
def email_relay_ingest(request: Request, body: EmailRelayBody):
    import email_relay

    _require_email_relay(request)
    conn = get_db()
    try:
        stats = email_relay.ingest_records(conn, body.records or [])
        return stats
    finally:
        conn.close()


@app.post("/api/sync/email")
def sync_email(wait: bool = False):
    import sync_runner

    try:
        if wait:
            status = sync_runner.run_email_sync_blocking(DB)
            if status.get("error"):
                raise HTTPException(500, status["error"])
            return status.get("result") or status
        return sync_runner.start_email_sync(DB)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e)) from e


@app.post("/api/sync/feishu-im")
def sync_feishu_im(wait: bool = False):
    import sync_runner

    try:
        if wait:
            status = sync_runner.run_feishu_im_sync_blocking(DB)
            if status.get("error"):
                if "not configured" in (status.get("error") or "").lower():
                    raise HTTPException(400, status["error"])
                raise HTTPException(500, status["error"])
            return status.get("result") or status
        return sync_runner.start_feishu_im_sync(DB)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e)) from e


@app.post("/api/sync/feishu")
def sync_feishu_all():
    try:
        import feishu_client

        if not feishu_client.feishu_configured():
            raise HTTPException(400, "Feishu user OAuth not configured")
        token = feishu_client.get_user_access_token()
        conn = get_db()
        calendar = feishu_client.sync_feishu_calendar_to_board(conn, token)
        tasks = feishu_client.sync_feishu_task_to_board(conn, token)
        im = {}
        try:
            import feishu_im_client

            im = feishu_im_client.sync_feishu_im_to_board(conn, token)
        except Exception as e:
            logger.warning("feishu im sync skipped: %s", e)
            im = {"error": str(e)}
        conn.close()
        return {"calendar": calendar, "tasks": tasks, "im": im}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, str(e)) from e


class AssistantChat(BaseModel):
    message: str
    section: str = "goals"


@app.get("/api/assistant/embed")
def assistant_embed():
    import assistant_service

    conn = get_db()
    try:
        return assistant_service.get_embed_frame_url(conn)
    finally:
        conn.close()


@app.get("/api/assistant/skills")
def assistant_skills():
    import assistant_service

    return {"skills": assistant_service.list_assistant_skills()}


@app.post("/api/assistant/chat")
def assistant_chat(data: AssistantChat):
    import assistant_service
    import json

    msg = (data.message or "").strip()
    if not msg:
        raise HTTPException(400, "message is required")
    section = (data.section or "goals").strip() or "goals"

    def event_stream():
        conn = get_db()
        try:
            for frame in assistant_service.stream_assistant_reply(
                conn, msg, section=section
            ):
                ev = frame.get("event") or "message"
                payload = json.dumps(frame.get("data") or {}, ensure_ascii=False)
                yield f"event: {ev}\ndata: {payload}\n\n"
        finally:
            conn.close()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/api/assistant/history")
def assistant_history(limit: int = 100):
    import assistant_service

    conn = get_db()
    try:
        messages = assistant_service.load_chat_history(conn, limit=limit)
        row = conn.execute(
            "SELECT hermes_session_id FROM assistant_state WHERE id='default'"
        ).fetchone()
        sid = (row[0] if row else "") or ""
        return {"messages": messages, "hermes_session_id": sid, "count": len(messages)}
    finally:
        conn.close()


@app.post("/api/assistant/reset")
def assistant_reset():
    import assistant_service

    conn = get_db()
    try:
        sid = assistant_service.reset_assistant_session(conn)
        if not sid:
            raise HTTPException(503, "无法连接 Hermes Agent")
        return {"ok": True, "hermes_session_id": sid}
    finally:
        conn.close()


class AssistantApprovalRespond(BaseModel):
    choice: str
    approval_id: str = ""
    session_id: str = ""


@app.post("/api/assistant/approval/respond")
def assistant_approval_respond(data: AssistantApprovalRespond):
    import assistant_service
    import hermes_client

    choice = (data.choice or "").strip().lower()
    if choice not in ("allow", "deny", "session", "always"):
        raise HTTPException(400, "choice must be allow|deny|session|always")
    conn = get_db()
    try:
        assistant_service.ensure_assistant_table(conn)
        row = conn.execute(
            "SELECT hermes_session_id FROM assistant_state WHERE id='default'"
        ).fetchone()
        sid = (data.session_id or (row[0] if row else "") or "").strip()
        if not sid:
            raise HTTPException(400, "no Hermes session")
        result = hermes_client.respond_approval(
            sid, choice, approval_id=(data.approval_id or "").strip()
        )
        return {"ok": True, "result": result}
    finally:
        conn.close()


_STATIC_DIR = Path(__file__).resolve().parent / "static"
if _STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
