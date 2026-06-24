#!/usr/bin/env python3
"""Rename legacy Hermes sessions from onboarding-dashboard background jobs."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from typing import Any, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import hermes_client

_ONBOARDING_TITLE = re.compile(r"^onboarding:", re.I)
_ONBOARDING_SLUG = re.compile(r"^onboarding-[a-z0-9-]+$", re.I)
_SKILL_IN_MSG = re.compile(
    r'onboarding-[a-z0-9-]+|"/onboarding-[a-z0-9-]+"|invoked the "onboarding-',
    re.I,
)


def _load_env() -> None:
    env_path = os.path.join(ROOT, ".env")
    if not os.path.isfile(env_path):
        return
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


def _ts_suffix(updated_at: Any) -> str:
    try:
        sec = float(updated_at)
    except (TypeError, ValueError):
        sec = datetime.now(timezone.utc).timestamp()
    return datetime.fromtimestamp(sec, tz=timezone.utc).strftime("%Y%m%d-%H%M%S")


def is_onboarding_session(title: str) -> bool:
    t = (title or "").strip()
    if _ONBOARDING_TITLE.match(t):
        return True
    if t == "onboarding-assistant" or t.startswith("onboarding-assistant@"):
        return True
    if _ONBOARDING_SLUG.match(t):
        return True
    return False


def needs_rename(title: str) -> bool:
    t = (title or "").strip()
    if t.startswith("onboarding:onboarding-"):
        return True
    if not t or t == "Untitled":
        return True
    if t.startswith("onboarding:") and "@" not in t:
        return True
    if _ONBOARDING_SLUG.match(t):
        return True
    return False


def infer_skill_slug(session: dict[str, Any]) -> Optional[str]:
    title = (session.get("title") or "").strip()
    if title.startswith("onboarding:"):
        rest = title[len("onboarding:") :]
        return rest.split("@", 1)[0] or None
    if _ONBOARDING_SLUG.match(title):
        return title
    sid = session.get("session_id") or ""
    if not sid:
        return None
    for msg in hermes_client.get_session_messages(str(sid), limit=40):
        if not isinstance(msg, dict) or msg.get("role") != "user":
            continue
        content = msg.get("content")
        if isinstance(content, list):
            text = " ".join(
                str(p.get("text") or "")
                for p in content
                if isinstance(p, dict) and p.get("type") == "text"
            )
        else:
            text = str(content or "")
        m = re.search(r"onboarding-intel-[a-z0-9-]+|onboarding-[a-z0-9-]+", text, re.I)
        if m:
            return hermes_client.skill_slug(m.group(0))
        if _SKILL_IN_MSG.search(text):
            m2 = re.search(r"onboarding-[a-z0-9-]+", text, re.I)
            if m2:
                return hermes_client.skill_slug(m2.group(0))
    return None


def proposed_title(session: dict[str, Any]) -> Optional[str]:
    title = (session.get("title") or "").strip()
    if title == "onboarding-assistant":
        return None
    if title.startswith("onboarding:onboarding-"):
        return title.replace("onboarding:onboarding-", "onboarding:", 1)[:80]
    if title.startswith("onboarding:") and "@" in title and not title.startswith("onboarding:onboarding-"):
        return None
    slug = infer_skill_slug(session)
    if not slug:
        return None
    if slug.startswith("onboarding-"):
        slug = slug[len("onboarding-") :]
    ts = _ts_suffix(session.get("updated_at") or session.get("created_at"))
    if slug == "assistant":
        return "onboarding-assistant"
    return f"onboarding:{slug}@{ts}"[:80]


def list_sessions() -> list[dict[str, Any]]:
    data = hermes_client.http_json("GET", f"{hermes_client.HERMES_BASE_URL}/api/sessions")
    sessions = data.get("sessions") if isinstance(data, dict) else None
    return sessions if isinstance(sessions, list) else []


def main() -> int:
    _load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Print only, no rename")
    parser.add_argument("--include-tagged", action="store_true", help="Also fix onboarding:* without @timestamp")
    parser.add_argument(
        "--delete-ephemeral",
        action="store_true",
        help="Delete onboarding:*@* temp sessions (keeps onboarding-assistant)",
    )
    args = parser.parse_args()

    if args.delete_ephemeral:
        stats = hermes_client.purge_ephemeral_onboarding_sessions()
        print(json.dumps(stats, ensure_ascii=False))
        return 0

    renamed = 0
    skipped = 0
    for session in list_sessions():
        if not isinstance(session, dict):
            continue
        sid = session.get("session_id")
        if not sid:
            continue
        title = (session.get("title") or "Untitled").strip()
        if args.include_tagged or needs_rename(title) or (
            title == "Untitled" and infer_skill_slug(session)
        ):
            new_title = proposed_title(session)
            if not new_title or new_title == title:
                skipped += 1
                continue
            print(f"{sid[:12]}…  {title!r} → {new_title!r}")
            if not args.dry_run:
                hermes_client.rename_session(str(sid), new_title)
            renamed += 1
        elif is_onboarding_session(title):
            skipped += 1

    print(json.dumps({"renamed": renamed, "skipped": skipped, "dry_run": args.dry_run}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
