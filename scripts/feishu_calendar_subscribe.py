#!/usr/bin/env python3
"""Subscribe personal calendar for calendar.calendar.event.changed_v4 push events.

Requires:
  - Platform: 飞书开放平台 → 事件与回调 → 添加 calendar.calendar.event.changed_v4
  - OAuth scope: calendar:calendar (or calendar:calendar:readonly)
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import feishu_client  # noqa: E402


def main() -> int:
    if not feishu_client.feishu_configured():
        print("Feishu OAuth not configured", file=sys.stderr)
        return 1
    token = feishu_client.get_user_access_token()
    sub = feishu_client.ensure_calendar_event_subscription(token)
    cal_id = sub.get("calendar_id", "")
    name = feishu_client.personal_calendar_summary(token)
    if sub.get("subscribed"):
        print(f"OK subscribed event changes: {name} ({cal_id[:32]}…)")
        return 0
    print(f"FAILED {name}: {sub.get('error', 'unknown')}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
