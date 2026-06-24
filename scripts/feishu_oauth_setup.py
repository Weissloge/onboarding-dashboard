#!/usr/bin/env python3
"""One-shot Feishu user OAuth setup for task sync.

Prerequisites (Feishu developer console):
  1. Permissions: task:task:read, task:task:write, calendar:calendar, offline_access
  2. Redirect URL: http://127.0.0.1:8765/callback

Usage:
  export FEISHU_APP_ID=cli_xxx
  export FEISHU_APP_SECRET=xxx
  python3 scripts/feishu_oauth_setup.py

After success, add the printed lines to server /opt/onboarding-dashboard/.env
"""
import json
import os
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Optional
from urllib.parse import parse_qs, quote, urlparse
from urllib.request import Request, urlopen

APP_ID = os.environ.get("FEISHU_APP_ID", "").strip()
APP_SECRET = os.environ.get("FEISHU_APP_SECRET", "").strip()
REDIRECT_URI = os.environ.get("FEISHU_OAUTH_REDIRECT", "http://127.0.0.1:8765/callback")
PORT = int(os.environ.get("FEISHU_OAUTH_PORT", "8765"))
SCOPES = os.environ.get(
    "FEISHU_OAUTH_SCOPES",
    "task:task:read task:task:write offline_access calendar:calendar "
    "im:chat:readonly im:message:readonly "
    "drive:drive:readonly docx:document:readonly docs:doc:readonly "
    "wiki:wiki:readonly wiki:space:retrieve search:docs:read "
    "drive:drive docx:document",
).strip()

AUTH_URL = "https://accounts.feishu.cn/open-apis/authen/v1/authorize"
TOKEN_URL = "https://open.feishu.cn/open-apis/authen/v2/oauth/token"


def parse_oauth_response(data: dict) -> dict:
    if data.get("code") not in (0, None):
        raise RuntimeError(f"OAuth failed: {data}")
    inner = data.get("data")
    if isinstance(inner, dict) and (inner.get("access_token") or inner.get("refresh_token")):
        return inner
    if data.get("access_token") or data.get("refresh_token"):
        return data
    return inner or {}


def exchange_code(code: str) -> dict:
    body = json.dumps(
        {
            "grant_type": "authorization_code",
            "client_id": APP_ID,
            "client_secret": APP_SECRET,
            "code": code,
            "redirect_uri": REDIRECT_URI,
        }
    ).encode()
    req = Request(
        TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urlopen(req) as resp:
        data = json.loads(resp.read())
    return parse_oauth_response(data)


def build_authorize_url() -> str:
    scope = quote(SCOPES)
    redirect = quote(REDIRECT_URI, safe="")
    return (
        f"{AUTH_URL}?client_id={APP_ID}"
        f"&redirect_uri={redirect}"
        f"&scope={scope}"
        f"&state=onboarding-dashboard"
    )


class CallbackHandler(BaseHTTPRequestHandler):
    result: Optional[dict] = None

    def log_message(self, fmt, *args):
        return

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path != "/callback":
            self.send_error(404)
            return
        qs = parse_qs(parsed.query)
        if "error" in qs:
            CallbackHandler.result = {"error": qs.get("error", [""])[0]}
        elif "code" in qs:
            try:
                CallbackHandler.result = exchange_code(qs["code"][0])
            except Exception as e:
                CallbackHandler.result = {"error": str(e)}
        else:
            CallbackHandler.result = {"error": "missing code in callback"}
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        if CallbackHandler.result.get("error"):
            body = f"<h2>授权失败</h2><pre>{CallbackHandler.result['error']}</pre>"
        else:
            body = "<h2>授权成功</h2><p>可以关闭此页面，回到终端查看 refresh_token。</p>"
        self.wfile.write(body.encode("utf-8"))


def main():
    if not APP_ID or not APP_SECRET:
        print("ERROR: set FEISHU_APP_ID and FEISHU_APP_SECRET first")
        print("  export FEISHU_APP_ID=cli_xxx")
        print("  export FEISHU_APP_SECRET=xxx")
        sys.exit(1)

    url = build_authorize_url()
    print("1) 确保飞书开发者后台已配置重定向 URL:")
    print(f"     {REDIRECT_URI}")
    print("2) 确保已申请权限: task/calendar/offline + im:chat:readonly + im:message:readonly")
    print("3) 浏览器将打开授权页，请用「优则聘」账号登录并点击同意\n")
    print(f"   {url}\n")

    server = HTTPServer(("127.0.0.1", PORT), CallbackHandler)
    webbrowser.open(url)
    print(f"等待授权回调 (http://127.0.0.1:{PORT}/callback) ...")
    while CallbackHandler.result is None:
        server.handle_request()

    data = CallbackHandler.result
    if data.get("error"):
        print(f"\nFAILED: {data['error']}")
        sys.exit(1)

    refresh = data.get("refresh_token", "")
    access = data.get("access_token", "")
    expires = data.get("expires_in", "")
    open_id = (data.get("open_id") or data.get("user_id") or "").strip()

    if not refresh:
        print("\nFAILED: 未拿到 refresh_token。常见原因：")
        print("  - 飞书应用未开通 offline_access 权限")
        print("  - 授权页未勾选/未同意 offline 相关权限")
        print(f"  API 返回: {json.dumps(data, ensure_ascii=False)}")
        sys.exit(1)

    print("\n=== 授权成功，把下面几行写入服务器 .env ===\n")
    if open_id:
        print(f"FEISHU_USER_OPEN_ID={open_id}")
    print(f"FEISHU_USER_REFRESH_TOKEN={refresh}")
    if access:
        print(f"# FEISHU_USER_ACCESS_TOKEN={access}  # 临时，约 {expires}s 有效")
    print("\n服务器路径: /opt/onboarding-dashboard/.env")
    print("写入后运行 task sync 脚本即可拉取「我负责的」待办。")

    cache_path = os.environ.get(
        "FEISHU_TOKEN_CACHE",
        os.path.join(os.path.dirname(os.path.dirname(__file__)), ".feishu_token.json"),
    )
    try:
        cache = {"refresh_token": refresh}
        if access:
            cache["access_token"] = access
            try:
                cache["access_expires_at"] = __import__("time").time() + int(expires or 7200)
            except (TypeError, ValueError):
                pass
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(cache, f)
        print(f"\n(local) token cache written: {cache_path}")
    except OSError as e:
        print(f"\n(local) token cache write skipped: {e}")


if __name__ == "__main__":
    main()
