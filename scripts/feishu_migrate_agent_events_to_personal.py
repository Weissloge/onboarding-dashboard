#!/usr/bin/env python3
"""Move board todo calendar events off agent calendars (东马/冬马) onto personal only.

For each pending todo linked to Feishu:
  1. If the event is active on an agent calendar → delete it there (tenant token)
  2. If not yet on personal calendar → create there and update feishu_event_id
  3. Always set feishu_calendar_id to personal
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import feishu_client
from feishu_client import (
    ddl_to_feishu_time,
    delete_calendar_event_for_todo,
    feishu_configured,
    feishu_req,
    get_user_access_token,
    is_personal_calendar,
    list_calendar_events,
    list_user_calendars,
    resolve_personal_calendar_id,
)

DB = os.environ.get("DB", os.environ.get("DB_PATH", os.path.join(ROOT, "data.db")))
TZ_CST = timezone(timedelta(hours=8))
AGENT_CAL_RE = re.compile(r"东马|冬马|hermas|hermes", re.I)


def _time_window(days_back: int = 60, days_forward: int = 120) -> tuple[int, int]:
    now = datetime.now(tz=TZ_CST)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_ts = int((today - timedelta(days=days_back)).timestamp())
    end_ts = int((today + timedelta(days=days_forward)).timestamp())
    return start_ts, end_ts


def _agent_calendars(token: str) -> list[dict]:
    out: list[dict] = []
    for cal in list_user_calendars(token):
        cid = (cal.get("calendar_id") or "").strip()
        name = (cal.get("summary") or cal.get("name") or "").strip()
        if cid and AGENT_CAL_RE.search(name):
            out.append({"calendar_id": cid, "summary": name})
    return out


def _active_event_ids(token: str, calendar_id: str, start_ts: int, end_ts: int) -> set[str]:
    ids: set[str] = set()
    for ev in list_calendar_events(token, calendar_id, start_ts, end_ts):
        eid = (ev.get("event_id") or ev.get("id") or "").strip()
        status = (ev.get("status") or "").lower()
        if eid and status not in ("cancelled", "canceled"):
            ids.add(eid)
    return ids


def _agent_active_by_eid(
    token: str, start_ts: int, end_ts: int
) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for cal in _agent_calendars(token):
        cid = cal["calendar_id"]
        for ev in list_calendar_events(token, cid, start_ts, end_ts):
            eid = (ev.get("event_id") or ev.get("id") or "").strip()
            status = (ev.get("status") or "").lower()
            if not eid or status in ("cancelled", "canceled"):
                continue
            found[eid] = {
                "calendar_id": cid,
                "calendar_name": cal["summary"],
                "title": (ev.get("summary") or "").strip(),
            }
    return found


def ensure_board_events_on_personal_only(
    conn: sqlite3.Connection,
    token: str,
    *,
    apply: bool = False,
    days_back: int = 60,
    days_forward: int = 120,
) -> dict:
    personal_id = resolve_personal_calendar_id(token)
    start_ts, end_ts = _time_window(days_back, days_forward)
    personal_active = _active_event_ids(token, personal_id, start_ts, end_ts)
    agent_by_eid = _agent_active_by_eid(token, start_ts, end_ts)

    rows = conn.execute(
        """
        SELECT id, title, stage, ddl, note, feishu_event_id, feishu_calendar_id
        FROM todos
        WHERE feishu_event_id != ''
          AND stage NOT IN ('done', 'abandoned')
        """
    ).fetchall()

    stats = {
        "checked": len(rows),
        "agent_removed": 0,
        "personal_created": 0,
        "db_updated": 0,
        "errors": 0,
    }

    for row in rows:
        todo_id, title, _stage, ddl, note, eid, stored_cal = row
        eid = (eid or "").strip()
        stored_cal = (stored_cal or "").strip()
        on_agent = eid in agent_by_eid
        on_personal = eid in personal_active
        wrong_cal_in_db = stored_cal and not is_personal_calendar(stored_cal, token)
        needs_work = on_agent or not on_personal or wrong_cal_in_db

        if not needs_work:
            continue

        print(f"\nFIX todo={todo_id} {title!r}")
        print(f"  event={eid[:32]}… agent={on_agent} personal={on_personal}")

        if not apply:
            if on_agent:
                print(f"  -> would remove from {agent_by_eid[eid]['calendar_name']}")
            if not on_personal:
                print("  -> would create on personal calendar")
            else:
                print("  -> would update DB to personal calendar only")
            continue

        agent_cal = stored_cal
        if on_agent:
            agent_cal = agent_by_eid[eid]["calendar_id"]
            try:
                delete_calendar_event_for_todo(agent_cal, eid, token)
                stats["agent_removed"] += 1
                print(f"  -> removed from agent calendar")
            except RuntimeError as e:
                stats["errors"] += 1
                print(f"  -> agent delete failed: {e}")

        new_eid = eid
        if not on_personal:
            if not ddl:
                print("  SKIP: no ddl, cannot create personal event")
                stats["errors"] += 1
                continue
            start_t, end_t = ddl_to_feishu_time(ddl.strip())
            body = {"summary": title.strip(), "start_time": start_t, "end_time": end_t}
            if note and note.strip():
                body["description"] = note.strip()[:500]
            resp = feishu_req(
                "POST",
                f"/calendar/v4/calendars/{personal_id}/events",
                body=body,
                token=token,
            )
            new_eid = (resp.get("data") or {}).get("event", {}).get("event_id", "")
            if not new_eid:
                stats["errors"] += 1
                print("  -> FAIL: create returned no event_id")
                continue
            stats["personal_created"] += 1
            personal_active.add(new_eid)
            print(f"  -> created on personal: {new_eid[:32]}…")

        synced_at = datetime.now(tz=TZ_CST).isoformat()
        conn.execute(
            """
            UPDATE todos
            SET feishu_event_id=?, feishu_calendar_id=?, feishu_synced_at=?
            WHERE id=?
            """,
            (new_eid, personal_id, synced_at, todo_id),
        )
        stats["db_updated"] += 1

    if apply:
        conn.commit()
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ensure board todo events are on personal calendar only"
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Perform changes (default: dry-run)",
    )
    args = parser.parse_args()

    if not feishu_configured():
        print("ERROR: Feishu not configured")
        sys.exit(1)

    token = get_user_access_token()
    print("[auth] ok")
    if not args.apply:
        print("DRY-RUN (pass --apply to migrate)\n")

    conn = sqlite3.connect(DB)
    try:
        stats = ensure_board_events_on_personal_only(conn, token, apply=args.apply)
    finally:
        conn.close()

    print(
        "\nSummary: checked={checked} agent_removed={agent_removed} "
        "personal_created={personal_created} db_updated={db_updated} errors={errors}".format(
            **stats
        )
    )


if __name__ == "__main__":
    main()
