#!/usr/bin/env python3
"""Set Feishu webhook encryption secrets in server .env (never commit values).

Usage:
  python3 scripts/set_feishu_webhook_env.py TOKEN ENCRYPT_KEY
  python3 scripts/set_feishu_webhook_env.py --env-file /opt/onboarding-dashboard/.env TOKEN ENCRYPT_KEY

Values come from 飞书开放平台 → 应用 → 事件与回调 → Encrypt Key / Verification Token.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path


def _upsert_env_line(text: str, key: str, value: str) -> str:
    line = f"{key}={value}"
    if re.search(rf"^{re.escape(key)}=", text, re.M):
        return re.sub(rf"^{re.escape(key)}=.*", line, text, flags=re.M)
    if text and not text.endswith("\n"):
        text += "\n"
    return text + line + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Update Feishu webhook secrets in .env")
    parser.add_argument("--env-file", default=os.environ.get("ONBOARDING_ENV_PATH", ".env"))
    parser.add_argument("verification_token")
    parser.add_argument("encrypt_key")
    args = parser.parse_args()

    path = Path(args.env_file)
    if not path.is_file():
        print(f"Missing env file: {path}", file=sys.stderr)
        return 1

    text = path.read_text(encoding="utf-8")
    text = _upsert_env_line(text, "FEISHU_VERIFICATION_TOKEN", args.verification_token.strip())
    text = _upsert_env_line(text, "FEISHU_ENCRYPT_KEY", args.encrypt_key.strip())
    path.write_text(text, encoding="utf-8")
    print(f"Updated {path}: FEISHU_VERIFICATION_TOKEN, FEISHU_ENCRYPT_KEY")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
