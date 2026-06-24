#!/usr/bin/env python3
"""Delete Feishu calendar events that no longer have a matching board todo.

Use after deleting todos on the board (especially legacy events on 东马/Agent calendars).

Examples:
  # Preview orphans on agent calendars (东马/冬马/hermas)
  python3 scripts/feishu_purge_orphan_events.py

  # Actually delete
  python3 scripts/feishu_purge_orphan_events.py --apply

  # Also scan personal calendar
  python3 scripts/feishu_purge_orphan_events.py --include-personal --apply
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import feishu_client
from feishu_client import (
    delete_calendar_event_for_todo,
    feishu_configured,
    get_user_access_token,
    list_calendar_events,
    list_user_calendars,
)

try:
    from scripts.feishu_migrate_agent_events_to_personal import (
        ensure_board_events_on_personal_only,
    )
except ImportError:
    from feishu_migrate_agent_events_to_personal import (
        ensure_board_events_on_personal_only,
    )

DB = os.environ.get("DB", os.environ.get("DB_PATH", os.path.join(ROOT, "data.db")))
TZ_CST = timezone(timedelta(hours=8))

AGENT_CAL_RE = re.compile(r"东马|冬马|hermas|hermes", re.I)


def _board_event_ids(conn: sqlite3.Connection) -> set[str]:
    ids: set[str] = set()
    for row in conn.execute(
        "SELECT feishu_event_id FROM todos WHERE feishu_event_id != ''"
    ):
        ids.add(row[0].strip())
    return ids


def _excluded_event_ids(conn: sqlite3.Connection) -> set[str]:
    feishu_client.ensure_feishu_sync_exclusions(conn)
    ids: set[str] = set()
    for row in conn.execute(
        "SELECT external_id FROM feishu_sync_exclusions WHERE kind='calendar'"
    ):
        if row[0]:
            ids.add(row[0].strip())
    return ids


def _target_calendars(
    token: str, *, include_personal: bool, personal_cal_id: str
) -> list[dict]:
    out: list[dict] = []
    for cal in list_user_calendars(token):
        cid = (cal.get("calendar_id") or "").strip()
        name = (cal.get("summary") or cal.get("name") or "").strip()
        if not cid:
            continue
        if include_personal and cid == personal_cal_id:
            out.append({"calendar_id": cid, "summary": name, "kind": "personal"})
            continue
        if AGENT_CAL_RE.search(name):
            out.append({"calendar_id": cid, "summary": name, "kind": "agent"})
    return out


def purge_orphans(
    conn: sqlite3.Connection,
    token: str,
    *,
    apply: bool = False,
    include_personal: bool = False,
    days_back: int = 60,
    days_forward: int = 120,
) -> dict:
    board_ids = _board_event_ids(conn)
    excluded_ids = _excluded_event_ids(conn)
    personal_id = feishu_client.resolve_personal_calendar_id(token)
    calendars = _target_calendars(
        token, include_personal=include_personal, personal_cal_id=personal_id
    )

    now = datetime.now(tz=TZ_CST)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start_ts = int((today - timedelta(days=days_back)).timestamp())
    end_ts = int((today + timedelta(days=days_forward)).timestamp())

    stats = {
        "calendars": len(calendars),
        "events_seen": 0,
        "orphans": 0,
        "deleted": 0,
        "errors": 0,
        "kept": 0,
        "board_on_agent": 0,
    }

    for cal in calendars:
        cal_id = cal["calendar_id"]
        cal_name = cal["summary"]
        print(f"\n=== {cal_name} ({cal['kind']}) ===")
        try:
            events = list_calendar_events(token, cal_id, start_ts, end_ts)
        except RuntimeError as e:
            print(f"  list failed: {e}")
            stats["errors"] += 1
            continue

        for ev in events:
            eid = (ev.get("event_id") or ev.get("id") or "").strip()
            if not eid:
                continue
            stats["events_seen"] += 1
            title = (ev.get("summary") or ev.get("event_name") or "").strip()
            status = (ev.get("status") or "").lower()
            if status in ("cancelled", "canceled"):
                stats["kept"] += 1
                continue

            on_board = eid in board_ids
            user_deleted = eid in excluded_ids

            if on_board and not user_deleted:
                if cal["kind"] == "agent":
                    stats["board_on_agent"] += 1
                    print(
                        f"  BOARD on agent (will move to personal): "
                        f"{title[:40]!r} id={eid[:24]}…"
                    )
                else:
                    stats["kept"] += 1
                continue

            stats["orphans"] += 1
            reason = "看板无对应待办" if not on_board else "看板已删除(exclusion)"
            ddl = feishu_client.event_start_to_ddl(ev.get("start_time")) or "?"
            print(f"  ORPHAN [{reason}] {title[:40]!r} ddl={ddl} id={eid[:24]}…")

            if not apply:
                continue
            try:
                delete_calendar_event_for_todo(cal_id, eid, token)
                feishu_client.exclude_from_feishu_sync(conn, "calendar", eid)
                stats["deleted"] += 1
                print("    -> deleted")
            except RuntimeError as e:
                stats["errors"] += 1
                print(f"    -> FAIL: {e}")

    if apply:
        conn.commit()

    if stats["board_on_agent"] and apply:
        print("\n=== Migrating board events off agent calendars -> personal ===")
        migrate_stats = ensure_board_events_on_personal_only(conn, token, apply=True)
        stats["board_migrated"] = migrate_stats.get("agent_removed", 0) + migrate_stats.get(
            "personal_created", 0
        )
        print(
            "Migrate summary: agent_removed={agent_removed} personal_created={personal_created} "
            "db_updated={db_updated} errors={errors}".format(**migrate_stats)
        )
    elif stats["board_on_agent"]:
        print(
            f"\nNote: {stats['board_on_agent']} board-linked event(s) still on agent calendar "
            "(run with --apply to move them to personal)"
        )

    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Purge orphan Feishu calendar events")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually delete (default: dry-run preview only)",
    )
    parser.add_argument(
        "--include-personal",
        action="store_true",
        help="Also scan personal primary calendar",
    )
    parser.add_argument("--days-back", type=int, default=60)
    parser.add_argument("--days-forward", type=int, default=120)
    args = parser.parse_args()

    if not feishu_configured():
        print("ERROR: FEISHU_APP_ID/SECRET/USER_REFRESH_TOKEN not configured")
        sys.exit(1)

    try:
        token = get_user_access_token()
    except RuntimeError as e:
        print(f"ERROR: {e}")
        print("Run: ./scripts/feishu_reauth_im.sh")
        sys.exit(1)

    print("[auth] ok")
    if not args.apply:
        print("DRY-RUN (pass --apply to delete)\n")

    conn = sqlite3.connect(DB)
    try:
        stats = purge_orphans(
            conn,
            token,
            apply=args.apply,
            include_personal=args.include_personal,
            days_back=args.days_back,
            days_forward=args.days_forward,
        )
    finally:
        conn.close()

    print(
        "\nSummary: calendars={calendars} seen={events_seen} orphans={orphans} "
        "deleted={deleted} kept={kept} board_on_agent={board_on_agent} errors={errors}".format(
            **{k: stats[k] for k in stats if k != "board_migrated"}
        )
    )
    if stats.get("board_migrated"):
        print(f"Board events migrated to personal: {stats['board_migrated']}")


if __name__ == "__main__":
    main()
