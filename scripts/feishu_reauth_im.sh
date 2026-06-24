#!/usr/bin/env bash
# Re-authorize Feishu user OAuth (incl. IM scopes) and write refresh_token to production.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/volc-ecs-2.pem}"
SSH_HOST="${SSH_HOST:-root@YOUR_SERVER_IP}"
REMOTE_ENV="/opt/onboarding-dashboard/.env"
REMOTE_DIR="/opt/onboarding-dashboard"

echo "=== Feishu IM re-auth → production ==="

if [[ ! -f "$SSH_KEY" ]]; then
  echo "ERROR: SSH key not found: $SSH_KEY"
  exit 1
fi

# Load app credentials from server (never print secrets)
eval "$(ssh -i "$SSH_KEY" "$SSH_HOST" "grep -E '^FEISHU_APP_ID=|^FEISHU_APP_SECRET=' '$REMOTE_ENV'")"

if [[ -z "${FEISHU_APP_ID:-}" || -z "${FEISHU_APP_SECRET:-}" ]]; then
  echo "ERROR: FEISHU_APP_ID/SECRET missing on server"
  exit 1
fi

export FEISHU_APP_ID FEISHU_APP_SECRET
export FEISHU_OAUTH_SCOPES="${FEISHU_OAUTH_SCOPES:-task:task:read task:task:write offline_access calendar:calendar im:chat:readonly im:message:readonly drive:drive:readonly docx:document:readonly docs:doc:readonly wiki:wiki:readonly wiki:space:retrieve search:docs:read drive:drive docx:document}"

echo "Scopes: $FEISHU_OAUTH_SCOPES"
echo ""
echo ">>> 浏览器将打开飞书授权页，请用你的账号登录并点击「同意」。"
echo ""

OUT="$(mktemp)"
if ! python3 "$ROOT/scripts/feishu_oauth_setup.py" 2>&1 | tee "$OUT"; then
  echo "OAuth failed — see output above"
  exit 1
fi

REFRESH="$(grep '^FEISHU_USER_REFRESH_TOKEN=' "$OUT" | cut -d= -f2- | tr -d '\r')"
OPEN_ID="$(grep '^FEISHU_USER_OPEN_ID=' "$OUT" | cut -d= -f2- | tr -d '\r' || true)"
LOCAL_CACHE="$ROOT/.feishu_token.json"

if [[ -z "$REFRESH" ]]; then
  echo "ERROR: no refresh_token in oauth output"
  exit 1
fi

echo ""
echo "=== Writing token to $SSH_HOST ==="

REFRESH_B64="$(printf '%s' "$REFRESH" | base64 | tr -d '\n')"
OPEN_ID_B64="$(printf '%s' "$OPEN_ID" | base64 | tr -d '\n')"
CACHE_B64=""
if [[ -f "$LOCAL_CACHE" ]]; then
  CACHE_B64="$(base64 < "$LOCAL_CACHE" | tr -d '\n')"
fi

ssh -i "$SSH_KEY" "$SSH_HOST" "python3 - <<PY
import base64, json, re, pathlib
refresh = base64.b64decode('$REFRESH_B64').decode()
open_id = base64.b64decode('$OPEN_ID_B64').decode()
env_path = pathlib.Path('$REMOTE_ENV')
text = env_path.read_text()
if re.search(r'^FEISHU_USER_REFRESH_TOKEN=', text, re.M):
    text = re.sub(r'^FEISHU_USER_REFRESH_TOKEN=.*', f'FEISHU_USER_REFRESH_TOKEN={refresh}', text, flags=re.M)
else:
    text += f'\nFEISHU_USER_REFRESH_TOKEN={refresh}\n'
if open_id and re.search(r'^FEISHU_USER_OPEN_ID=', text, re.M):
    text = re.sub(r'^FEISHU_USER_OPEN_ID=.*', f'FEISHU_USER_OPEN_ID={open_id}', text, flags=re.M)
elif open_id:
    text += f'FEISHU_USER_OPEN_ID={open_id}\n'
env_path.write_text(text)
cache_path = pathlib.Path('$REMOTE_DIR/.feishu_token.json')
cache_b64 = '$CACHE_B64'
if cache_b64:
    cache_path.write_text(base64.b64decode(cache_b64).decode())
else:
    cache_path.write_text(json.dumps({'refresh_token': refresh}))
try:
    cache_path.chmod(0o600)
except OSError:
    pass
print('env + token file updated')
PY
systemctl restart onboarding-api
sleep 2
curl -s -o /tmp/im_test.json -w 'IM sync HTTP %{http_code}\n' -X POST http://127.0.0.1:8000/api/sync/feishu-im
head -c 300 /tmp/im_test.json
echo
"

rm -f "$OUT"
echo "Done."
