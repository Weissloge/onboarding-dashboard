"""Feishu Open API helpers — user OAuth + Task v2."""
import fcntl
import hashlib
import json
import logging
import os
import re
import sqlite3
import time
from datetime import datetime, timezone, timedelta
from typing import Optional
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

APP_ID = os.environ.get("FEISHU_APP_ID", "").strip()
APP_SECRET = os.environ.get("FEISHU_APP_SECRET", "").strip()
TOKEN_CACHE = os.environ.get(
    "FEISHU_TOKEN_CACHE",
    os.path.join(os.path.dirname(__file__), ".feishu_token.json"),
)
TOKEN_URL = "https://open.feishu.cn/open-apis/authen/v2/oauth/token"
API_BASE = "https://open.feishu.cn/open-apis"

TZ_CST = timezone(timedelta(hours=8))
logger = logging.getLogger("onboarding.feishu")

ACCESS_TOKEN_BUFFER_SEC = 120


def _todo_row_for_capture(conn: sqlite3.Connection, todo_id: str) -> dict:
    row = conn.execute("SELECT * FROM todos WHERE id=?", (todo_id,)).fetchone()
    return dict(row) if row else {"id": todo_id}


def _goal_row_for_capture(conn: sqlite3.Connection, goal_id: Optional[str]) -> Optional[dict]:
    if not goal_id:
        return None
    row = conn.execute("SELECT * FROM goals WHERE id=?", (goal_id,)).fetchone()
    return dict(row) if row else None

PERSONAL_CALENDAR_ID = os.environ.get("FEISHU_PERSONAL_CALENDAR_ID", "").strip()
_personal_calendar_id_cache: Optional[str] = None
_tenant_token_cache: dict = {"token": "", "expires_at": 0.0}


def get_tenant_access_token() -> str:
    """App (tenant) access token — for calendars/events created by this Feishu app."""
    if not APP_ID or not APP_SECRET:
        raise RuntimeError("FEISHU_APP_ID/SECRET not configured")
    if _tenant_token_cache["token"] and time.time() < _tenant_token_cache["expires_at"] - 60:
        return _tenant_token_cache["token"]
    req = Request(
        f"{API_BASE}/auth/v3/tenant_access_token/internal",
        data=json.dumps({"app_id": APP_ID, "app_secret": APP_SECRET}).encode(),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read())
    if data.get("code") not in (0, None):
        raise RuntimeError(f"tenant token failed: {data}")
    token = data.get("tenant_access_token", "")
    if not token:
        raise RuntimeError(f"No tenant_access_token in response: {data}")
    expire = int(data.get("expire") or 7200)
    _tenant_token_cache["token"] = token
    _tenant_token_cache["expires_at"] = time.time() + expire
    return token


def _env_file_path() -> str:
    explicit = os.environ.get("ONBOARDING_ENV_PATH", "").strip()
    if explicit:
        return explicit
    return os.path.join(os.path.dirname(TOKEN_CACHE) or ".", ".env")


def _persist_env_refresh_token(refresh_token: str) -> None:
    """Keep .env in sync — Feishu refresh tokens are single-use and rotate on every refresh."""
    if not refresh_token:
        return
    env_path = _env_file_path()
    if not os.path.isfile(env_path):
        return
    try:
        text = open(env_path, encoding="utf-8").read()
        line = f"FEISHU_USER_REFRESH_TOKEN={refresh_token}"
        if re.search(r"^FEISHU_USER_REFRESH_TOKEN=", text, re.M):
            text = re.sub(
                r"^FEISHU_USER_REFRESH_TOKEN=.*",
                line,
                text,
                count=1,
                flags=re.M,
            )
        else:
            if text and not text.endswith("\n"):
                text += "\n"
            text += line + "\n"
        tmp = env_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, env_path)
    except OSError as e:
        logger.warning("could not update .env refresh_token: %s", e)


def _load_token_cache() -> dict:
    try:
        with open(TOKEN_CACHE, encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data
    except (OSError, json.JSONDecodeError):
        pass
    refresh = os.environ.get("FEISHU_USER_REFRESH_TOKEN", "").strip()
    return {"refresh_token": refresh} if refresh else {}


def _load_cached_refresh_token() -> str:
    return (_load_token_cache().get("refresh_token") or "").strip()


def _access_token_valid(cache: dict) -> bool:
    token = (cache.get("access_token") or "").strip()
    expires_at = cache.get("access_expires_at")
    if not token or expires_at is None:
        return False
    try:
        return time.time() < float(expires_at) - ACCESS_TOKEN_BUFFER_SEC
    except (TypeError, ValueError):
        return False


def invalidate_access_token_cache() -> None:
    """Force next API call to refresh (e.g. after Feishu 401 token expired)."""
    cache = _load_token_cache()
    cache.pop("access_token", None)
    cache.pop("access_expires_at", None)
    _persist_token_cache(cache, sync_env=False)


def _persist_token_cache(cache: dict, *, sync_env: bool = True) -> None:
    refresh = (cache.get("refresh_token") or "").strip()
    if refresh:
        os.environ["FEISHU_USER_REFRESH_TOKEN"] = refresh
        if sync_env:
            _persist_env_refresh_token(refresh)
    try:
        tmp = TOKEN_CACHE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, TOKEN_CACHE)
        try:
            os.chmod(TOKEN_CACHE, 0o600)
        except OSError:
            pass
    except OSError as e:
        logger.error("could not write token cache %s: %s", TOKEN_CACHE, e)
        raise


def _persist_refresh_token(refresh_token: str) -> None:
    if not refresh_token:
        return
    cache = _load_token_cache()
    cache["refresh_token"] = refresh_token
    _persist_token_cache(cache)


def feishu_configured() -> bool:
    return bool(APP_ID and APP_SECRET and _load_cached_refresh_token())


def _is_feishu_token_expired_error(err_body: str, payload: Optional[dict] = None) -> bool:
    blob = (err_body or "").lower()
    if "99991677" in blob or "authentication token expired" in blob:
        return True
    if payload:
        code = payload.get("code")
        msg = (payload.get("msg") or "").lower()
        if code == 99991677 or "token expired" in msg:
            return True
    return False


def feishu_req(method, path, body=None, token=None, query=None, *, _retry: bool = True):
    url = f"{API_BASE}{path}"
    if query:
        url = f"{url}?{urlencode(query)}"
    data = json.dumps(body).encode() if body is not None else None
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8",
    }
    req = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read())
    except HTTPError as e:
        try:
            err_body = e.read().decode("utf-8", errors="replace")[:500]
        except Exception:
            err_body = "<no body>"
        if _retry and e.code == 401 and _is_feishu_token_expired_error(err_body):
            logger.info("Feishu access token expired on %s, refreshing…", path)
            invalidate_access_token_cache()
            new_token = get_user_access_token()
            return feishu_req(
                method, path, body=body, token=new_token, query=query, _retry=False
            )
        raise RuntimeError(f"Feishu API {method} {path} -> {e.code}: {err_body}") from e
    if payload.get("code") not in (0, None):
        if _retry and _is_feishu_token_expired_error("", payload):
            logger.info("Feishu access token expired (code) on %s, refreshing…", path)
            invalidate_access_token_cache()
            new_token = get_user_access_token()
            return feishu_req(
                method, path, body=body, token=new_token, query=query, _retry=False
            )
        raise RuntimeError(f"Feishu API {method} {path} -> {payload}")
    return payload


def parse_oauth_response(data: dict) -> dict:
    if data.get("code") not in (0, None):
        raise RuntimeError(f"OAuth failed: {data}")
    inner = data.get("data")
    if isinstance(inner, dict) and (inner.get("access_token") or inner.get("refresh_token")):
        return inner
    if data.get("access_token") or data.get("refresh_token"):
        return data
    return inner or {}


def get_user_access_token() -> str:
    cache = _load_token_cache()
    if _access_token_valid(cache):
        return cache["access_token"]

    if not APP_ID or not APP_SECRET:
        raise RuntimeError("FEISHU_APP_ID/SECRET/USER_REFRESH_TOKEN not configured")

    lock_path = TOKEN_CACHE + ".lock"
    os.makedirs(os.path.dirname(TOKEN_CACHE) or ".", exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as lock_f:
        fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX)
        try:
            cache = _load_token_cache()
            if _access_token_valid(cache):
                return cache["access_token"]

            refresh = (cache.get("refresh_token") or "").strip()
            if not refresh:
                raise RuntimeError("FEISHU_APP_ID/SECRET/USER_REFRESH_TOKEN not configured")

            body = {
                "grant_type": "refresh_token",
                "client_id": APP_ID,
                "client_secret": APP_SECRET,
                "refresh_token": refresh,
            }
            req = Request(
                TOKEN_URL,
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json; charset=utf-8"},
                method="POST",
            )
            try:
                with urlopen(req, timeout=30) as resp:
                    data = json.loads(resp.read())
            except HTTPError as e:
                err_body = e.read().decode("utf-8", errors="replace")[:800]
                if "invalid_grant" in err_body or "20064" in err_body:
                    raise RuntimeError(
                        "飞书 refresh_token 已失效（飞书单次轮换；可能因并发刷新冲突）。"
                        "请重新运行: ./scripts/feishu_reauth_im.sh"
                    ) from e
                raise RuntimeError(f"Feishu OAuth refresh failed: {err_body}") from e
            payload = parse_oauth_response(data)
            token = payload.get("access_token", "")
            new_refresh = (payload.get("refresh_token") or refresh).strip()
            expires_in = int(payload.get("expires_in") or 7200)
            if not token:
                raise RuntimeError(f"No access_token in refresh response: {data}")

            cache["access_token"] = token
            cache["refresh_token"] = new_refresh
            cache["access_expires_at"] = time.time() + expires_in
            _persist_token_cache(cache)
            logger.info("Feishu access token refreshed (expires_in=%ss)", expires_in)
            return token
        finally:
            fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)


def due_to_ddl(due: Optional[dict]) -> Optional[str]:
    if not due:
        return None
    ts = due.get("timestamp")
    if not ts:
        return None
    try:
        ms = int(ts)
    except (TypeError, ValueError):
        return None
    dt = datetime.fromtimestamp(ms / 1000, tz=TZ_CST)
    if due.get("is_all_day"):
        return dt.strftime("%Y-%m-%d")
    return dt.strftime("%Y-%m-%d %H:%M")


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATETIME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?$")
_UNIX_RE = re.compile(r"^\d{10}$")


def ddl_to_feishu_time(ddl: str):
    """Convert board ddl string to Feishu event start/end descriptors."""
    s = (ddl or "").strip()
    if _UNIX_RE.match(s):
        ts = int(s)
        return (
            {"timestamp": str(ts), "timezone": "Asia/Shanghai"},
            {"timestamp": str(ts + 3600), "timezone": "Asia/Shanghai"},
        )
    m = _DATETIME_RE.match(s)
    if m:
        y_m_d, hh, mm, ss = m.group(1), m.group(2), m.group(3), m.group(4) or "00"
        dt = datetime.fromisoformat(f"{y_m_d}T{hh}:{mm}:{ss}").replace(tzinfo=TZ_CST)
        ts = int(dt.timestamp())
        return (
            {"timestamp": str(ts), "timezone": "Asia/Shanghai"},
            {"timestamp": str(ts + 3600), "timezone": "Asia/Shanghai"},
        )
    if _DATE_RE.match(s):
        return ({"date": s}, {"date": s})
    today = datetime.now(tz=TZ_CST).strftime("%Y-%m-%d")
    return ({"date": today}, {"date": today})


def list_my_tasks(token: str, completed: Optional[bool] = None, page_size: int = 100):
    items = []
    page_token = None
    while True:
        query = {"page_size": page_size, "type": "my_tasks"}
        if completed is not None:
            query["completed"] = "true" if completed else "false"
        if page_token:
            query["page_token"] = page_token
        resp = feishu_req("GET", "/task/v2/tasks", token=token, query=query)
        data = resp.get("data") or {}
        items.extend(data.get("items") or [])
        if not data.get("has_more"):
            break
        page_token = data.get("page_token")
        if not page_token:
            break
    return items


def complete_task(token: str, task_guid: str) -> None:
    ts = str(int(time.time() * 1000))
    feishu_req(
        "PATCH",
        f"/task/v2/tasks/{task_guid}",
        body={"task": {"completed_at": ts}, "update_fields": ["completed_at"]},
        token=token,
    )


def reopen_task(token: str, task_guid: str) -> None:
    feishu_req(
        "PATCH",
        f"/task/v2/tasks/{task_guid}",
        body={"task": {"completed_at": "0"}, "update_fields": ["completed_at"]},
        token=token,
    )


def task_is_done(task: dict) -> bool:
    if task.get("status") == "done":
        return True
    completed_at = task.get("completed_at")
    return bool(completed_at and str(completed_at) not in ("0", ""))


def feishu_event_todo_id(event_id: str) -> str:
    """Stable todo id for a Feishu calendar event (avoids truncated-id collisions)."""
    digest = hashlib.sha256(event_id.strip().encode()).hexdigest()[:16]
    return f"fs_{digest}"


def feishu_task_todo_id(task_guid: str) -> str:
    """Stable todo id for a Feishu task."""
    digest = hashlib.sha256(task_guid.strip().encode()).hexdigest()[:16]
    return f"ft_{digest}"


def _legacy_feishu_event_todo_id(event_id: str) -> str:
    return "fs_" + event_id.replace("-", "")[:12]


def _legacy_feishu_task_todo_id(task_guid: str) -> str:
    return "ft_" + task_guid.replace("-", "")[:12]


def _find_todo_by_feishu_event(conn: sqlite3.Connection, event_id: str) -> Optional[dict]:
    row = conn.execute(
        "SELECT * FROM todos WHERE feishu_event_id=? LIMIT 1", (event_id,)
    ).fetchone()
    if row:
        return dict(row)
    for tid in (feishu_event_todo_id(event_id), _legacy_feishu_event_todo_id(event_id)):
        row = conn.execute("SELECT * FROM todos WHERE id=? LIMIT 1", (tid,)).fetchone()
        if row:
            return dict(row)
    return None


def _find_todo_by_feishu_task(conn: sqlite3.Connection, task_guid: str) -> Optional[dict]:
    row = conn.execute(
        "SELECT * FROM todos WHERE feishu_task_guid=? LIMIT 1", (task_guid,)
    ).fetchone()
    if row:
        return dict(row)
    for tid in (feishu_task_todo_id(task_guid), _legacy_feishu_task_todo_id(task_guid)):
        row = conn.execute("SELECT * FROM todos WHERE id=? LIMIT 1", (tid,)).fetchone()
        if row:
            return dict(row)
    return None


def ensure_todo_feishu_columns(conn: sqlite3.Connection) -> None:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(todos)")}
    if "source" not in cols:
        conn.execute("ALTER TABLE todos ADD COLUMN source TEXT DEFAULT 'manual'")
    if "feishu_event_id" not in cols:
        conn.execute("ALTER TABLE todos ADD COLUMN feishu_event_id TEXT DEFAULT ''")
    if "feishu_task_guid" not in cols:
        conn.execute("ALTER TABLE todos ADD COLUMN feishu_task_guid TEXT DEFAULT ''")
    if "feishu_synced_at" not in cols:
        conn.execute("ALTER TABLE todos ADD COLUMN feishu_synced_at TEXT DEFAULT ''")
    if "feishu_calendar_id" not in cols:
        conn.execute("ALTER TABLE todos ADD COLUMN feishu_calendar_id TEXT DEFAULT ''")
    conn.commit()


def ensure_feishu_sync_exclusions(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS feishu_sync_exclusions (
            kind TEXT NOT NULL,
            external_id TEXT NOT NULL,
            excluded_at TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (kind, external_id)
        )
        """
    )
    conn.commit()


def is_feishu_sync_excluded(conn: sqlite3.Connection, kind: str, external_id: str) -> bool:
    if not external_id:
        return False
    ensure_feishu_sync_exclusions(conn)
    row = conn.execute(
        "SELECT 1 FROM feishu_sync_exclusions WHERE kind=? AND external_id=?",
        (kind, external_id),
    ).fetchone()
    return bool(row)


def exclude_from_feishu_sync(conn: sqlite3.Connection, kind: str, external_id: str) -> None:
    if not external_id:
        return
    ensure_feishu_sync_exclusions(conn)
    conn.execute(
        "INSERT OR IGNORE INTO feishu_sync_exclusions(kind, external_id) VALUES (?,?)",
        (kind, external_id.strip()),
    )


def exclude_todo_from_feishu_resync(conn: sqlite3.Connection, todo_row: dict) -> None:
    """User deleted a synced todo — do not re-import from calendar/task sync."""
    eid = (todo_row.get("feishu_event_id") or "").strip()
    guid = (todo_row.get("feishu_task_guid") or "").strip()
    if eid:
        exclude_from_feishu_sync(conn, "calendar", eid)
    if guid:
        exclude_from_feishu_sync(conn, "task", guid)


def sync_feishu_task_to_board(conn: sqlite3.Connection, token: str) -> dict:
    """Pull Feishu my_tasks into todos; push done status back to Feishu."""
    ensure_todo_feishu_columns(conn)
    now = datetime.now(tz=TZ_CST).isoformat()

    incomplete = list_my_tasks(token, completed=False)
    incomplete_guids = {t["guid"] for t in incomplete if t.get("guid")}

    inserted = updated = pulled_done = pushed_done = 0

    existing_by_guid = {
        r["feishu_task_guid"]: dict(r)
        for r in conn.execute(
            "SELECT * FROM todos WHERE feishu_task_guid != ''"
        ).fetchall()
    }

    for task in incomplete:
        guid = task.get("guid")
        if not guid:
            continue
        if is_feishu_sync_excluded(conn, "task", guid):
            continue
        title = (task.get("summary") or "").strip()
        if not title:
            continue
        ddl = due_to_ddl(task.get("due"))
        row = existing_by_guid.get(guid) or _find_todo_by_feishu_task(conn, guid)
        if not row:
            tid = feishu_task_todo_id(guid)
            conn.execute(
                "INSERT INTO todos(id,title,domain,stage,priority,ddl,source,"
                "feishu_task_guid,feishu_synced_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (tid, title, "work", "pending", "medium", ddl, "feishu_task", guid, now),
            )
            inserted += 1
            existing_by_guid[guid] = {"id": tid, "feishu_task_guid": guid, "title": title, "ddl": ddl, "stage": "pending"}
            try:
                import memory_capture

                cap_row = _todo_row_for_capture(conn, tid)
                memory_capture.capture_todo_event(
                    action="create",
                    todo_id=tid,
                    row=cap_row,
                    channel="feishu_task",
                    related_goal=_goal_row_for_capture(conn, cap_row.get("goal_id")),
                )
            except Exception:
                pass
            continue
        changes = {}
        if row["title"] != title:
            changes["title"] = title
        if (row["ddl"] or "") != (ddl or ""):
            changes["ddl"] = ddl
        # 看板已标记 done 时，不因飞书仍为 incomplete 而改回 pending
        if changes:
            changes["feishu_synced_at"] = now
            changes["updated_at"] = now
            sets = ", ".join(f"{k}=?" for k in changes)
            conn.execute(
                f"UPDATE todos SET {sets} WHERE id=?",
                (*changes.values(), row["id"]),
            )
            updated += 1
            try:
                import memory_capture

                cap_row = _todo_row_for_capture(conn, row["id"])
                cap_prev = dict(row)
                memory_capture.capture_todo_event(
                    action="update",
                    todo_id=row["id"],
                    row=cap_row,
                    prev=cap_prev,
                    channel="feishu_task",
                    changed_fields=list(changes.keys()),
                    related_goal=_goal_row_for_capture(conn, cap_row.get("goal_id")),
                )
            except Exception:
                pass

    for guid, row in existing_by_guid.items():
        if row["stage"] == "done" or guid in incomplete_guids:
            continue
        conn.execute(
            "UPDATE todos SET stage='done', feishu_synced_at=?, updated_at=? WHERE id=?",
            (now, now, row["id"]),
        )
        pulled_done += 1
        try:
            import memory_capture

            cap_row = _todo_row_for_capture(conn, row["id"])
            memory_capture.capture_todo_event(
                action="update",
                todo_id=row["id"],
                row=cap_row,
                prev=dict(row),
                channel="feishu_task",
                changed_fields=["stage"],
                related_goal=_goal_row_for_capture(conn, cap_row.get("goal_id")),
            )
        except Exception:
            pass

    for row in conn.execute(
        "SELECT id, feishu_task_guid FROM todos "
        "WHERE source='feishu_task' AND feishu_task_guid != '' AND stage='done'"
    ):
        guid = row["feishu_task_guid"]
        if guid not in incomplete_guids:
            continue
        try:
            complete_task(token, guid)
            conn.execute(
                "UPDATE todos SET feishu_synced_at=? WHERE id=?",
                (now, row["id"]),
            )
            pushed_done += 1
        except RuntimeError as e:
            print(f"[push] complete failed {guid[:8]}: {e}")

    conn.commit()
    return {
        "inserted": inserted,
        "updated": updated,
        "pulled_done": pulled_done,
        "pushed_done": pushed_done,
        "incomplete_remote": len(incomplete),
    }


def event_start_to_ddl(start_time: Optional[dict]) -> Optional[str]:
    if not start_time:
        return None
    if start_time.get("date"):
        return start_time["date"]
    ts = start_time.get("timestamp")
    if not ts:
        return None
    try:
        sec = int(ts)
        if sec > 10**12:
            sec //= 1000
        dt = datetime.fromtimestamp(sec, tz=TZ_CST)
        return dt.strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return str(ts)


def event_time_to_datetime(time_obj: Optional[dict], *, as_end: bool = False) -> Optional[datetime]:
    """Parse Feishu calendar start_time / end_time to aware datetime (CST)."""
    if not time_obj:
        return None
    if time_obj.get("date"):
        try:
            d = datetime.strptime(time_obj["date"], "%Y-%m-%d").replace(tzinfo=TZ_CST)
        except ValueError:
            return None
        if as_end:
            return d.replace(hour=23, minute=59, second=59, microsecond=999999)
        return d.replace(hour=0, minute=0, second=0, microsecond=0)
    ts = time_obj.get("timestamp")
    if ts is None:
        return None
    try:
        sec = int(ts)
        if sec > 10**12:
            sec //= 1000
        return datetime.fromtimestamp(sec, tz=TZ_CST)
    except (TypeError, ValueError):
        return None


def is_calendar_event_expired(ev: dict, now: Optional[datetime] = None) -> bool:
    """True when the event end (or inferred end) is before now."""
    now = now or datetime.now(tz=TZ_CST)
    end_dt = event_time_to_datetime(ev.get("end_time"), as_end=True)
    if end_dt is None:
        start_dt = event_time_to_datetime(ev.get("start_time"), as_end=False)
        if start_dt is None:
            return False
        if (ev.get("start_time") or {}).get("date"):
            end_dt = event_time_to_datetime(ev.get("start_time"), as_end=True)
        else:
            end_dt = start_dt + timedelta(hours=1)
    return end_dt < now


def list_user_calendars(token: str, page_size: int = 100):
    calendars = []
    page_token = None
    while True:
        query = {"page_size": page_size}
        if page_token:
            query["page_token"] = page_token
        resp = feishu_req("GET", "/calendar/v4/calendars", token=token, query=query)
        data = resp.get("data") or {}
        calendars.extend(data.get("calendar_list") or [])
        if not data.get("has_more"):
            break
        page_token = data.get("page_token")
        if not page_token:
            break
    return calendars


def list_calendar_events(token: str, calendar_id: str, start_ts: int, end_ts: int, page_size: int = 100):
    items = []
    page_token = None
    while True:
        query = {
            "page_size": page_size,
            "start_time": str(start_ts),
            "end_time": str(end_ts),
        }
        if page_token:
            query["page_token"] = page_token
        resp = feishu_req(
            "GET",
            f"/calendar/v4/calendars/{calendar_id}/events",
            token=token,
            query=query,
        )
        data = resp.get("data") or {}
        items.extend(data.get("items") or [])
        if not data.get("has_more"):
            break
        page_token = data.get("page_token")
        if not page_token:
            break
    return items


def get_user_primary_calendar_id(token: str) -> str:
    resp = feishu_req("POST", "/calendar/v4/calendars/primary", token=token, body={})
    data = resp.get("data") or {}
    cal = data.get("calendar") or {}
    cid = cal.get("calendar_id", "")
    if cid:
        return cid
    for item in data.get("calendars") or []:
        cal = item.get("calendar") or item
        if cal.get("type") == "primary" and cal.get("calendar_id"):
            return cal["calendar_id"]
    raise RuntimeError(f"No primary calendar: {resp}")


def resolve_personal_calendar_id(token: str, *, force_refresh: bool = False) -> str:
    """User personal calendar for pull/push (default: OAuth primary / 用户)."""
    global _personal_calendar_id_cache
    if PERSONAL_CALENDAR_ID:
        return PERSONAL_CALENDAR_ID
    if _personal_calendar_id_cache and not force_refresh:
        return _personal_calendar_id_cache
    cid = get_user_primary_calendar_id(token)
    _personal_calendar_id_cache = cid
    return cid


def is_personal_calendar(cal_id: str, token: str) -> bool:
    if not (cal_id or "").strip():
        return False
    try:
        return cal_id.strip() == resolve_personal_calendar_id(token)
    except RuntimeError:
        return False


def personal_calendar_summary(token: str) -> str:
    try:
        personal_id = resolve_personal_calendar_id(token)
        for cal in list_user_calendars(token):
            if cal.get("calendar_id") == personal_id:
                return (cal.get("summary") or cal.get("name") or "主日历").strip()
    except RuntimeError:
        pass
    return "主日历"


def subscribe_calendar_event_changes(token: str, calendar_id: str) -> dict:
    """Establish user-level subscription so calendar.calendar.event.changed_v4 fires."""
    resp = feishu_req(
        "POST",
        f"/calendar/v4/calendars/{calendar_id}/events/subscription",
        token=token,
        body={},
    )
    return resp.get("data") or {}


def ensure_calendar_event_subscription(token: str) -> dict:
    """Idempotent: subscribe personal calendar for push events (also needs platform event config)."""
    cal_id = resolve_personal_calendar_id(token)
    try:
        subscribe_calendar_event_changes(token, cal_id)
        return {"calendar_id": cal_id, "subscribed": True}
    except RuntimeError as e:
        logger.warning("calendar event subscription failed for %s…: %s", cal_id[:24], e)
        return {"calendar_id": cal_id, "subscribed": False, "error": str(e)}


def handle_calendar_event_removed(conn: sqlite3.Connection, event_id: str) -> dict:
    """Feishu deleted a calendar event — stop re-import; drop feishu-only todos."""
    eid = (event_id or "").strip()
    if not eid:
        return {"skipped": True}
    exclude_from_feishu_sync(conn, "calendar", eid)
    row = _find_todo_by_feishu_event(conn, eid)
    if not row:
        return {"excluded": eid, "todo_removed": False}
    if (row.get("source") or "") == "feishu":
        conn.execute("DELETE FROM todos WHERE id=?", (row["id"],))
        return {"excluded": eid, "todo_removed": True, "todo_id": row["id"]}
    conn.execute(
        "UPDATE todos SET feishu_event_id='', feishu_calendar_id='' WHERE id=?",
        (row["id"],),
    )
    return {"excluded": eid, "todo_unlinked": True, "todo_id": row["id"]}


def prune_orphan_feishu_calendar_todos(
    conn: sqlite3.Connection, token: str, active_event_ids: set[str]
) -> int:
    """Reconcile: remove feishu-sourced todos whose event no longer exists on personal calendar."""
    personal_cal_id = resolve_personal_calendar_id(token)
    pruned = 0
    rows = conn.execute(
        "SELECT id, feishu_event_id, feishu_calendar_id, source FROM todos "
        "WHERE feishu_event_id != '' AND source='feishu'"
    ).fetchall()
    for row in rows:
        eid = (row["feishu_event_id"] or "").strip()
        cal_id = (row["feishu_calendar_id"] or "").strip()
        if not eid or eid in active_event_ids:
            continue
        if cal_id and cal_id != personal_cal_id:
            continue
        if is_feishu_sync_excluded(conn, "calendar", eid):
            continue
        exclude_from_feishu_sync(conn, "calendar", eid)
        conn.execute("DELETE FROM todos WHERE id=?", (row["id"],))
        pruned += 1
    return pruned


def push_manual_todos_to_feishu_calendar(conn: sqlite3.Connection, token: str) -> int:
    """Push board manual todos (with ddl, no event id) to personal calendar."""
    cal_id = resolve_personal_calendar_id(token)
    todos = conn.execute(
        "SELECT * FROM todos WHERE source='manual' "
        "AND (feishu_event_id IS NULL OR feishu_event_id='') "
        "AND ddl IS NOT NULL AND ddl!='' AND stage!='done'"
    ).fetchall()
    pushed = 0
    for t in todos:
        title = t["title"]
        ddl = t["ddl"]
        start_t, end_t = ddl_to_feishu_time(ddl)
        try:
            resp = feishu_req(
                "POST",
                f"/calendar/v4/calendars/{cal_id}/events",
                body={"summary": title, "start_time": start_t, "end_time": end_t},
                token=token,
            )
            eid = (resp.get("data") or {}).get("event", {}).get("event_id", "")
            if eid:
                conn.execute(
                    "UPDATE todos SET feishu_event_id=?, feishu_calendar_id=? WHERE id=?",
                    (eid, cal_id, t["id"]),
                )
                pushed += 1
        except RuntimeError as e:
            logger.warning("calendar push failed for %s: %s", t["id"], e)
    if pushed:
        conn.commit()
    return pushed


def sync_feishu_calendar_to_board(
    conn: sqlite3.Connection,
    token: str,
    days_back: int = 0,
    days_forward: int = 90,
    *,
    reconcile: bool = False,
) -> dict:
    """Pull user's calendar events (own + invited) into todos.

    Only imports events that have not ended yet. Query window starts at today 00:00
    (days_back=0) so expired past events are not pulled into the board.
    """
    ensure_todo_feishu_columns(conn)
    now_dt = datetime.now(tz=TZ_CST)
    today_start = now_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    start_ts = int((today_start - timedelta(days=max(days_back, 0))).timestamp())
    end_ts = int((today_start + timedelta(days=days_forward)).timestamp())
    synced_at = now_dt.isoformat()

    personal_cal_id = resolve_personal_calendar_id(token)
    personal_name = personal_calendar_summary(token)
    calendars = [{"calendar_id": personal_cal_id, "summary": personal_name}]
    events_by_id = {}
    skipped_pull = 0
    try:
        for ev in list_calendar_events(token, personal_cal_id, start_ts, end_ts):
            eid = ev.get("event_id") or ev.get("id")
            if not eid or eid in events_by_id:
                continue
            if is_feishu_sync_excluded(conn, "calendar", eid):
                skipped_pull += 1
                continue
            events_by_id[eid] = {"event": ev, "calendar_id": personal_cal_id}
    except RuntimeError as e:
        logger.warning("[calendar] pull personal %s failed: %s", personal_name, e)

    existing = {
        r["feishu_event_id"]: dict(r)
        for r in conn.execute(
            "SELECT * FROM todos WHERE feishu_event_id != ''"
        ).fetchall()
    }

    inserted = updated = skipped = expired_skipped = 0
    for eid, wrapped in events_by_id.items():
        ev = wrapped["event"]
        cal_id = wrapped["calendar_id"]
        if is_feishu_sync_excluded(conn, "calendar", eid):
            skipped += 1
            continue
        if (ev.get("status") or "").lower() in ("cancelled", "canceled"):
            skipped += 1
            continue
        title = (ev.get("summary") or ev.get("event_name") or ev.get("name") or "").strip()
        if not title:
            skipped += 1
            continue
        row = existing.get(eid) or _find_todo_by_feishu_event(conn, eid)
        if is_calendar_event_expired(ev, now=now_dt):
            exclude_from_feishu_sync(conn, "calendar", eid)
            if not row:
                expired_skipped += 1
                continue
            # 已有待办：过期日程不再回写 title/ddl，避免部署后 cron 把旧日程「刷新回来」
            expired_skipped += 1
            continue
        ddl = event_start_to_ddl(ev.get("start_time")) or ""
        note = (ev.get("description") or "").strip()[:500]
        if not row:
            tid = feishu_event_todo_id(eid)
            conn.execute(
                "INSERT INTO todos(id,title,domain,stage,priority,ddl,note,source,feishu_event_id,"
                "feishu_calendar_id,feishu_synced_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (tid, title, "work", "pending", "medium", ddl, note, "feishu", eid, cal_id, synced_at),
            )
            inserted += 1
            existing[eid] = {"id": tid, "feishu_event_id": eid, "title": title, "ddl": ddl, "note": note}
            try:
                import memory_capture

                cap_row = _todo_row_for_capture(conn, tid)
                memory_capture.capture_todo_event(
                    action="create",
                    todo_id=tid,
                    row=cap_row,
                    channel="feishu_calendar",
                    related_goal=_goal_row_for_capture(conn, cap_row.get("goal_id")),
                )
            except Exception:
                pass
            continue
        changes = {}
        if (row.get("feishu_event_id") or "") != eid:
            changes["feishu_event_id"] = eid
        if (row.get("source") or "") not in ("feishu", "feishu_task"):
            changes["source"] = "feishu"
        if row["title"] != title:
            changes["title"] = title
        if (row["ddl"] or "") != ddl:
            changes["ddl"] = ddl
        if (row.get("note") or "") != note:
            changes["note"] = note
        if (row.get("feishu_calendar_id") or "") != cal_id:
            changes["feishu_calendar_id"] = cal_id
        if changes:
            changes["feishu_synced_at"] = synced_at
            changes["updated_at"] = synced_at
            sets = ", ".join(f"{k}=?" for k in changes)
            conn.execute(
                f"UPDATE todos SET {sets} WHERE id=?",
                (*changes.values(), row["id"]),
            )
            updated += 1
            try:
                import memory_capture

                cap_row = _todo_row_for_capture(conn, row["id"])
                memory_capture.capture_todo_event(
                    action="update",
                    todo_id=row["id"],
                    row=cap_row,
                    prev=dict(row),
                    channel="feishu_calendar",
                    changed_fields=list(changes.keys()),
                    related_goal=_goal_row_for_capture(conn, cap_row.get("goal_id")),
                )
            except Exception:
                pass
        else:
            skipped += 1

    pruned = 0
    if reconcile:
        pruned = prune_orphan_feishu_calendar_todos(
            conn, token, set(events_by_id.keys())
        )

    conn.commit()
    return {
        "calendars": len(calendars),
        "personal_calendar": personal_name,
        "personal_calendar_id": personal_cal_id,
        "events": len(events_by_id),
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped + skipped_pull,
        "expired_skipped": expired_skipped,
        "pruned": pruned,
        "mode": "reconcile" if reconcile else "incremental",
    }


def delete_calendar_event(token: str, calendar_id: str, event_id: str) -> None:
    feishu_req(
        "DELETE",
        f"/calendar/v4/calendars/{calendar_id}/events/{event_id}",
        token=token,
    )


def delete_calendar_event_for_todo(
    calendar_id: str, event_id: str, user_token: str
) -> None:
    """Delete a calendar event using the correct identity.

    Personal calendar → user_access_token.
    Agent/app calendar (e.g. 冬马) → tenant_access_token (events created by app).
    """
    cal_id = (calendar_id or "").strip()
    eid = (event_id or "").strip()
    if not cal_id or not eid:
        return
    if is_personal_calendar(cal_id, user_token):
        delete_calendar_event(user_token, cal_id, eid)
        return
    try:
        delete_calendar_event(user_token, cal_id, eid)
    except RuntimeError as e:
        if "191002" not in str(e) and "99991679" not in str(e):
            raise
        logger.info(
            "user token cannot delete on calendar %s…, retry with tenant token",
            cal_id[:16],
        )
    delete_calendar_event(get_tenant_access_token(), cal_id, eid)


def sync_todo_calendar(conn: sqlite3.Connection, todo_row: dict, token: str) -> None:
    """Create, update, or remove a Feishu calendar event for a board todo."""
    stage = todo_row.get("stage") or ""
    eid = (todo_row.get("feishu_event_id") or "").strip()
    cal_id = (todo_row.get("feishu_calendar_id") or "").strip()
    todo_id = todo_row["id"]
    synced_at = datetime.now(tz=TZ_CST).isoformat()

    if stage == "abandoned":
        if eid:
            if not cal_id:
                cal_id = resolve_personal_calendar_id(token)
            try:
                delete_calendar_event_for_todo(cal_id, eid, token)
            except RuntimeError as e:
                print(f"[calendar] delete event failed {eid[:8]}: {e}")
            conn.execute(
                "UPDATE todos SET feishu_event_id='', feishu_synced_at=? WHERE id=?",
                (synced_at, todo_id),
            )
            conn.commit()
        return

    if stage == "done":
        # Completed todos keep the Feishu calendar event for history; only abandoned deletes.
        return

    ddl = (todo_row.get("ddl") or "").strip()
    title = (todo_row.get("title") or "").strip()
    if not title or not ddl:
        return

    cal_id = resolve_personal_calendar_id(token)

    start_t, end_t = ddl_to_feishu_time(ddl)
    body = {"summary": title, "start_time": start_t, "end_time": end_t}
    note = (todo_row.get("note") or "").strip()
    if note:
        body["description"] = note[:500]

    if eid:
        stored_cal = (todo_row.get("feishu_calendar_id") or "").strip()
        if stored_cal and not is_personal_calendar(stored_cal, token):
            try:
                delete_calendar_event_for_todo(stored_cal, eid, token)
            except RuntimeError as e:
                logger.warning(
                    "migrate todo %s: delete agent event %s failed: %s",
                    todo_id,
                    eid[:12],
                    e,
                )
            try:
                feishu_req(
                    "PATCH",
                    f"/calendar/v4/calendars/{cal_id}/events/{eid}",
                    body=body,
                    token=token,
                )
                new_eid = eid
            except RuntimeError as e:
                if "193001" not in str(e) and "event not found" not in str(e).lower():
                    logger.warning(
                        "migrate todo %s: patch personal event %s failed: %s",
                        todo_id,
                        eid[:12],
                        e,
                    )
                resp = feishu_req(
                    "POST",
                    f"/calendar/v4/calendars/{cal_id}/events",
                    body=body,
                    token=token,
                )
                new_eid = (resp.get("data") or {}).get("event", {}).get("event_id", "")
            if not new_eid:
                return
            conn.execute(
                """
                UPDATE todos SET feishu_event_id=?, feishu_calendar_id=?, feishu_synced_at=?
                WHERE id=?
                """,
                (new_eid, cal_id, synced_at, todo_id),
            )
            conn.commit()
            return
        feishu_req(
            "PATCH",
            f"/calendar/v4/calendars/{cal_id}/events/{eid}",
            body=body,
            token=token,
        )
        conn.execute(
            "UPDATE todos SET feishu_calendar_id=?, feishu_synced_at=? WHERE id=?",
            (cal_id, synced_at, todo_id),
        )
        conn.commit()
        return

    if (todo_row.get("feishu_task_guid") or "").strip():
        return

    resp = feishu_req(
        "POST",
        f"/calendar/v4/calendars/{cal_id}/events",
        body=body,
        token=token,
    )
    new_eid = (resp.get("data") or {}).get("event", {}).get("event_id", "")
    if not new_eid:
        return
    conn.execute(
        "UPDATE todos SET feishu_event_id=?, feishu_calendar_id=?, feishu_synced_at=? WHERE id=?",
        (new_eid, cal_id, synced_at, todo_id),
    )
    conn.commit()


def remove_todo_calendar_event(conn: sqlite3.Connection, todo_row: dict, token: str) -> None:
    """Delete linked Feishu calendar event when todo is removed from board.

    Uses stored feishu_calendar_id (personal or legacy agent calendar); falls back to primary.
    """
    eid = (todo_row.get("feishu_event_id") or "").strip()
    if not eid:
        return
    cal_id = (todo_row.get("feishu_calendar_id") or "").strip()
    if not cal_id:
        cal_id = resolve_personal_calendar_id(token)
    try:
        delete_calendar_event_for_todo(cal_id, eid, token)
        logger.info(
            "deleted feishu calendar event %s (cal=%s…) for todo %s",
            eid[:12],
            cal_id[:12],
            todo_row.get("id"),
        )
    except RuntimeError as e:
        logger.warning("calendar delete on todo remove failed %s: %s", eid[:12], e)


def push_todo_calendar_sync(conn: sqlite3.Connection, todo_row: dict, token: str) -> None:
    """Backward-compatible alias."""
    sync_todo_calendar(conn, todo_row, token)


def push_todo_done_to_feishu(todo_row: dict) -> None:
    """If todo is linked to Feishu task and marked done, complete on Feishu."""
    if not feishu_configured():
        return
    guid = (todo_row.get("feishu_task_guid") or "").strip()
    if not guid:
        return
    if todo_row.get("stage") != "done":
        return
    token = get_user_access_token()
    complete_task(token, guid)
