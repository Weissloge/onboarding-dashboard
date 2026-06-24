#!/usr/bin/env python3
"""Dry-run or live test for communication auto-reply skill pipeline."""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _load_env() -> None:
    env_path = ROOT / ".env"
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def main() -> int:
    parser = argparse.ArgumentParser(description="Test auto-reply Hermes skill")
    parser.add_argument("--dry-run", action="store_true", help="skip Feishu send")
    parser.add_argument("--round-id", help="existing closed round id")
    parser.add_argument("--live", action="store_true", help="COMM_AUTO_REPLY_ENABLED=1")
    args = parser.parse_args()

    if args.dry_run:
        os.environ["COMM_AUTO_REPLY_DRY_RUN"] = "1"
    if args.live:
        os.environ["COMM_AUTO_REPLY_ENABLED"] = "1"

    _load_env()

    import communication_auto_reply
    import communication_classifier
    import communication_rounds
    from server import get_db

    if not communication_auto_reply.AUTO_REPLY_CONFIG.get("enabled"):
        print(json.dumps({"error": "COMM_AUTO_REPLY_ENABLED not set"}, ensure_ascii=False))
        return 2

    conn = get_db()
    try:
        if args.round_id:
            rnd = conn.execute(
                "SELECT * FROM conversation_rounds WHERE id=?", (args.round_id,)
            ).fetchone()
            if not rnd:
                print(json.dumps({"error": "round not found"}, ensure_ascii=False))
                return 1
            classification = {
                "purpose": rnd["purpose"],
                "is_high_priority": bool(rnd["is_high_priority"]),
                "todo_id": rnd["todo_id"],
                "goal_id": rnd["goal_id"],
                "link_confidence": rnd["link_confidence"],
                "reason": rnd["link_reason"],
            }
            result = communication_auto_reply.try_auto_reply_for_round(
                conn, args.round_id, classification
            )
            conn.commit()
            print(json.dumps(result or {}, ensure_ascii=False, indent=2))
            return 0 if result and result.get("ok") else 1

        # synthetic minimal payload smoke test (skill only)
        payload = {
            "current_round": [
                {"sender": "同事A", "text": "请问 API 限流默认是多少？", "at": ""}
            ],
            "previous_round": [],
            "classification": {
                "purpose": "consult",
                "is_high_priority": False,
                "todo_id": None,
                "goal_id": None,
                "link_confidence": "none",
                "reason": "咨询",
            },
            "chat_name": "测试群",
            "channel": "feishu",
            "initiator_name": "同事A",
            "conv_type": "group",
            "is_addressed_to_me": False,
            "prior_audits": [],
            "candidate_todos": communication_rounds.fetch_link_candidates(conn)["todos"][:5],
            "candidate_goals": communication_rounds.fetch_link_candidates(conn)["goals"][:5],
        }
        out = communication_auto_reply.generate_draft_via_hermes(payload)
        print(json.dumps(out or {"error": "no output"}, ensure_ascii=False, indent=2))
        return 0 if out and out.get("should_auto_reply") is not None else 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
