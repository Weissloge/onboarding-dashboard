#!/usr/bin/env python3
"""Classify communication — single message or conversation round."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import communication_classifier  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Classify communication message or round")
    parser.add_argument("--channel", default="feishu")
    parser.add_argument("--chat-mode", default="p2p")
    parser.add_argument("--chat-name", default="")
    parser.add_argument("--sender-name", default="")
    parser.add_argument("--sender-type", default="user")
    parser.add_argument("--text", default="")
    parser.add_argument("--json-file", help="JSON payload file")
    parser.add_argument("--round", action="store_true", help="classify as conversation round")
    parser.add_argument("--hermes-only", action="store_true")
    args = parser.parse_args()

    if args.json_file:
        data = json.loads(Path(args.json_file).read_text(encoding="utf-8"))
    else:
        data = {
            "channel": args.channel,
            "chat_mode": args.chat_mode,
            "chat_name": args.chat_name,
            "sender_name": args.sender_name,
            "sender_type": args.sender_type,
            "text": args.text,
        }

    if args.round or data.get("current_round"):
        if args.hermes_only:
            result = communication_classifier.classify_round_via_hermes(
                channel=data.get("channel", "feishu"),
                chat_id=data.get("chat_id", ""),
                chat_name=data.get("chat_name", ""),
                current_round=data.get("current_round") or [],
                previous_round=data.get("previous_round") or [],
                candidate_todos=data.get("candidate_todos") or [],
                candidate_goals=data.get("candidate_goals") or [],
                initiator_name=data.get("initiator_name", ""),
            )
            if not result:
                print(json.dumps({"error": "hermes unavailable"}, ensure_ascii=False))
                return 2
        else:
            result = communication_classifier.classify_round(
                channel=data.get("channel", "feishu"),
                chat_id=data.get("chat_id", ""),
                chat_name=data.get("chat_name", ""),
                current_round=data.get("current_round") or [{"sender": data.get("sender_name"), "text": data.get("text", ""), "at": ""}],
                previous_round=data.get("previous_round") or [],
                candidate_todos=data.get("candidate_todos") or [],
                candidate_goals=data.get("candidate_goals") or [],
                initiator_name=data.get("initiator_name", ""),
                chat_mode=data.get("chat_mode", "p2p"),
            )
    elif args.hermes_only:
        result = communication_classifier.classify_via_hermes(
            channel=data.get("channel", "feishu"),
            chat_mode=data.get("chat_mode", "group"),
            chat_name=data.get("chat_name", ""),
            sender_name=data.get("sender_name", ""),
            text=data.get("text", ""),
        )
        if not result:
            print(json.dumps({"error": "hermes unavailable"}, ensure_ascii=False))
            return 2
    else:
        result = communication_classifier.classify_message(
            channel=data.get("channel", "feishu"),
            chat_mode=data.get("chat_mode", "group"),
            chat_name=data.get("chat_name", ""),
            sender_name=data.get("sender_name", ""),
            sender_type=data.get("sender_type", "user"),
            text=data.get("text", ""),
        )

    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
