#!/usr/bin/env bash
# 发布冒烟测试 — onboarding-dashboard
# Usage: ./scripts/verify_release.sh
#        BASE_URL=https://your-domain.example.com ./scripts/verify_release.sh
#        ONBOARDING_AUTH_PASSWORD=... ./scripts/verify_release.sh  # when auth enabled
set -euo pipefail

BASE_URL="${BASE_URL:-https://your-domain.example.com}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PASS=0
FAIL=0
COOKIE_JAR=""

ok() { echo "  OK  $1"; PASS=$((PASS + 1)); }
ng() { echo "  FAIL $1"; FAIL=$((FAIL + 1)); }

load_auth_password() {
  if [[ -n "${ONBOARDING_AUTH_PASSWORD:-}" ]]; then
    return 0
  fi
  if [[ -f "$ROOT/.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source "$ROOT/.env"
    set +a
  elif [[ -f /opt/onboarding-dashboard/.env ]]; then
    set -a
    # shellcheck disable=SC1091
    source /opt/onboarding-dashboard/.env
    set +a
  fi
}

auth_login() {
  load_auth_password
  if [[ -z "${ONBOARDING_AUTH_PASSWORD:-}" ]]; then
    return 0
  fi
  COOKIE_JAR=$(mktemp)
  local code
  code=$(curl -s -o /tmp/ob_auth.json -w "%{http_code}" -c "$COOKIE_JAR" \
    -X POST "$BASE_URL/api/auth/login" \
    -H 'Content-Type: application/json' \
    -d "{\"password\":\"$ONBOARDING_AUTH_PASSWORD\"}" || echo "000")
  if [[ "$code" == "200" ]]; then
    ok "POST /api/auth/login"
  else
    ng "POST /api/auth/login (HTTP $code)"
    head -c 200 /tmp/ob_auth.json 2>/dev/null; echo
  fi
}

curl_auth() {
  if [[ -n "$COOKIE_JAR" && -f "$COOKIE_JAR" ]]; then
    curl -s -b "$COOKIE_JAR" "$@"
  else
    curl -s "$@"
  fi
}

check_http() {
  local name="$1" url="$2" expect="${3:-200}"
  local code
  code=$(curl_auth -o /tmp/ob_verify_body.json -w "%{http_code}" "$url" || echo "000")
  if [[ "$code" == "$expect" ]]; then
    ok "$name (HTTP $code)"
  else
    ng "$name (HTTP $code, want $expect)"
    head -c 200 /tmp/ob_verify_body.json 2>/dev/null; echo
  fi
}

check_json_field() {
  local name="$1" url="$2" field="$3"
  if curl_auth -sf "$url" | python3 -c "import sys,json; d=json.load(sys.stdin); assert '$field' in d" 2>/dev/null; then
    ok "$name has $field"
  else
    ng "$name missing $field"
  fi
}

echo "=== onboarding-dashboard verify ==="
echo "BASE_URL=$BASE_URL"
echo

auth_login

# Version file vs UI (local)
if [[ -f "$ROOT/VERSION" ]]; then
  ver=$(tr -d ' \n' < "$ROOT/VERSION")
  ok "VERSION file = $ver"
else
  ng "VERSION file missing"
fi

echo "--- API ---"
check_http "GET /api/stats" "$BASE_URL/api/stats"
check_json_field "stats" "$BASE_URL/api/stats" "total_todos"
check_http "GET /api/goals" "$BASE_URL/api/goals"
check_http "GET /api/todos" "$BASE_URL/api/todos?show_done=true"
check_http "GET /api/communications/tab-stats" "$BASE_URL/api/communications/tab-stats"
check_http "GET /api/communications" "$BASE_URL/api/communications?default_view=true"

check_http "GET /api/intel" "$BASE_URL/api/intel"
check_http "GET /api/intel/stats" "$BASE_URL/api/intel/stats"

echo "--- Feishu sync endpoints ---"
for ep in feishu feishu-calendar feishu-tasks feishu-im email intel; do
  code=$(curl_auth -o /tmp/ob_verify_sync.json -w "%{http_code}" -X POST "$BASE_URL/api/sync/$ep" || echo "000")
  if [[ "$code" == "200" ]]; then
    ok "POST /api/sync/$ep"
    if [[ "$ep" == "feishu-im" ]]; then
      if python3 - <<'PY' 2>/dev/null
import json
d=json.load(open("/tmp/ob_verify_sync.json"))
errors=int(d.get("errors") or 0)
seen=int(d.get("messages_seen") or 0)
chats=int(d.get("chats") or 0)
if chats > 0 and errors >= chats and seen == 0:
    raise SystemExit(1)
PY
      then
        ok "feishu-im message pull (no chat-level failures)"
      else
        ng "feishu-im returned 200 but all chats failed to list messages"
        head -c 200 /tmp/ob_verify_sync.json 2>/dev/null; echo
      fi
    fi
  elif [[ "$code" == "400" ]] && grep -q "OAuth not configured" /tmp/ob_verify_sync.json 2>/dev/null; then
    ng "POST /api/sync/$ep — OAuth not configured on server"
  else
    ng "POST /api/sync/$ep (HTTP $code)"
    head -c 200 /tmp/ob_verify_sync.json 2>/dev/null; echo
  fi
done

echo "--- Server-local (only if on ECS) ---"
if [[ -d /opt/onboarding-dashboard ]]; then
  if systemctl is-active --quiet onboarding-api 2>/dev/null; then
    ok "systemd onboarding-api active"
  else
    ng "systemd onboarding-api not active"
  fi
  if [[ -f /etc/cron.d/onboarding-feishu-sync ]]; then
    ok "cron /etc/cron.d/onboarding-feishu-sync exists"
  else
    ng "cron job missing"
  fi
  if [[ -f /etc/cron.d/onboarding-email-sync ]]; then
    ok "cron /etc/cron.d/onboarding-email-sync exists"
  else
    ng "email cron missing"
  fi
  if [[ -f /opt/onboarding-dashboard/.feishu_token.json ]]; then
    ok ".feishu_token.json present"
  else
    ng ".feishu_token.json missing (token rotation may break)"
  fi
else
  echo "  skip  (not on deployment host)"
fi

echo
echo "Result: $PASS passed, $FAIL failed"
[[ -n "$COOKIE_JAR" ]] && rm -f "$COOKIE_JAR"
if [[ "$FAIL" -gt 0 ]]; then
  echo "See docs/TROUBLESHOOTING.md and docs/ACCEPTANCE.md for next steps."
  exit 1
fi
echo "API checks passed. Run ./scripts/browser_smoke.sh (§零) then manual items in docs/ACCEPTANCE.md"
