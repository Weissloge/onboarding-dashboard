#!/usr/bin/env bash
# Browser UI smoke — complements scripts/verify_release.sh (API only).
# Usage: ./scripts/browser_smoke.sh
#        BASE_URL=https://your-domain.example.com ./scripts/browser_smoke.sh
#        ONBOARDING_AUTH_PASSWORD=... ./scripts/browser_smoke.sh
set -euo pipefail

BASE_URL="${BASE_URL:-https://your-domain.example.com}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PWCLI="${PWCLI:-$HOME/.codex/skills/playwright/scripts/playwright_cli.sh}"
EXPECTED_VER="$(tr -d ' \n' < "$ROOT/VERSION" 2>/dev/null || echo "")"

if [[ ! -x "$PWCLI" ]]; then
  echo "WARN: Playwright wrapper not found at $PWCLI"
  echo "      Run browser checks manually — see docs/ACCEPTANCE.md §零"
  exit 0
fi

load_auth_password() {
  if [[ -n "${ONBOARDING_AUTH_PASSWORD:-}" ]]; then return 0; fi
  if [[ -f "$ROOT/.env" ]]; then set -a; source "$ROOT/.env"; set +a
  elif [[ -f /opt/onboarding-dashboard/.env ]]; then set -a; source /opt/onboarding-dashboard/.env; set +a; fi
}

pass=0
fail=0

check() {
  local name="$1"
  local expr="$2"
  local raw result
  raw=$("$PWCLI" eval "$expr" 2>&1)
  result=$(echo "$raw" | awk '/^### Result/{flag=1; next} flag && /^###/{exit} flag{print}' | head -20 | tr -d '\n' | sed 's/^[[:space:]]*//')
  if echo "$result" | grep -qE 'ok\\":true|"ok":true'; then
    echo "  OK  $name"
    pass=$((pass + 1))
  else
    echo "  FAIL $name"
    echo "       ${result:-$raw}"
    fail=$((fail + 1))
  fi
}

close_modals() {
  "$PWCLI" press Escape >/dev/null 2>&1 || true
  sleep 0.5
  "$PWCLI" press Escape >/dev/null 2>&1 || true
  sleep 0.5
}

nav_menu() {
  local label="$1"
  local wait="${2:-4}"
  close_modals
  "$PWCLI" eval "(function(){ var items = document.querySelectorAll('.ant-menu .ant-menu-title-content'); for (var i=0;i<items.length;i++){ if(items[i].textContent.trim()==='$label'){ items[i].click(); return true; } } return false; })()" >/dev/null 2>&1 || true
  sleep "$wait"
}

click_comm_subtab() {
  local label="$1"
  local wait="${2:-3}"
  "$PWCLI" eval "(function(){ var tabs = document.querySelectorAll('.comm-tab-picker .chip-picker-option'); for (var i=0;i<tabs.length;i++){ if((tabs[i].textContent||'').indexOf('$label')>=0){ tabs[i].click(); return true; } } return false; })()" >/dev/null 2>&1 || true
  sleep "$wait"
}

echo "=== browser smoke ($BASE_URL) ==="
if [[ -n "$EXPECTED_VER" ]]; then
  echo "EXPECTED_VERSION=v$EXPECTED_VER"
fi
echo

load_auth_password
"$PWCLI" open "$BASE_URL/" >/dev/null
sleep 3

if [[ -n "${ONBOARDING_AUTH_PASSWORD:-}" ]]; then
  check "auth login" "JSON.stringify((function(){ var p='$ONBOARDING_AUTH_PASSWORD'; var r=new XMLHttpRequest(); r.open('POST','/api/auth/login',false); r.withCredentials=true; r.setRequestHeader('Content-Type','application/json'); r.send(JSON.stringify({password:p})); return {ok:r.status===200}; })())"
  "$PWCLI" eval "location.reload()" >/dev/null 2>&1 || true
  sleep 8
fi

nav_menu "待办" 6
check "todos page loads" "JSON.stringify({ ok: location.hash === '#todos' && document.body.innerText.includes('待办') && document.querySelectorAll('.todo-card').length > 0 })"

check "create todo + button" "JSON.stringify({ ok: (function(){ var btn = document.querySelector('.goals-toolbar .ant-btn-primary'); return btn && btn.textContent.trim() === '+'; })() })"

"$PWCLI" click ".goals-toolbar .ant-btn-primary" >/dev/null 2>&1 || true
sleep 2
check "create todo modal" "JSON.stringify({ ok: document.body.innerText.includes('新建待办') })"
check "todo chip pickers" "JSON.stringify({ ok: document.querySelectorAll('.todo-edit-modal .chip-picker-row').length >= 3 })"
close_modals

nav_menu "目标" 6
check "goals page loads" "JSON.stringify({ ok: location.hash === '#goals' && (document.querySelectorAll('.goal-card').length > 0 || document.body.innerText.includes('添加目标') || document.body.innerText.includes('层级')) })"

"$PWCLI" click "button.ant-btn-primary" >/dev/null 2>&1 || true
sleep 2
check "create goal modal" "JSON.stringify({ ok: document.body.innerText.includes('添加目标') || document.body.innerText.includes('层级') })"
close_modals

nav_menu "沟通" 8
check "communication tab loads" "JSON.stringify({ ok: location.hash === '#communication' && document.body.innerText.includes('重点对话') })"

click_comm_subtab "点对点沟通" 4
# Layout must render even when there are zero p2p cards (empty state OK).
check "communication p2p layout" "JSON.stringify({ ok: document.body.innerText.includes('未自动回复') && document.body.innerText.includes('已自动回复') && !!document.querySelector('.comm-audit-columns') })"

click_comm_subtab "群聊通知" 4
check "communication group layout" "JSON.stringify({ ok: document.body.innerText.includes('群聊') && document.body.innerText.includes('通知号') })"
check "communication card or empty" "JSON.stringify({ ok: (function(){ var hasCard = !!(document.querySelector('.comm-card-head') && document.querySelector('.comm-card-body') && document.querySelector('.comm-card-reply-row')); var empty = document.body.innerText.includes('暂无'); return hasCard || empty; })() })"
check "communication purpose chip or empty" "JSON.stringify({ ok: (function(){ if (document.querySelector('.comm-card')) return !!document.querySelector('.comm-purpose-chip'); return document.body.innerText.includes('暂无') || document.body.innerText.includes('群聊'); })() })"
check "communication read-reply sections or empty" "JSON.stringify({ ok: (function(){ var sec = document.querySelector('.comm-section-title--unread_unreplied') || document.querySelector('.comm-section-title--read_unreplied') || document.querySelector('.comm-section-title--replied'); return !!sec || document.body.innerText.includes('暂无'); })() })"

if [[ -n "$EXPECTED_VER" ]]; then
  check "version v$EXPECTED_VER" "JSON.stringify({ ok: document.title.includes('v$EXPECTED_VER') })"
else
  check "version in title" "JSON.stringify({ ok: /v\\d+\\.\\d+\\.\\d+/.test(document.title) })"
fi

click_comm_subtab "邮件" 3
check "communication email tab" "JSON.stringify({ ok: document.body.innerText.includes('邮件') && (document.body.innerText.includes('未读') || document.body.innerText.includes('暂无')) })"

nav_menu "资讯" 5
check "intel page loads" "JSON.stringify({ ok: location.hash === '#intel' && document.body.innerText.includes('同步资讯') && document.getElementById('root').innerHTML.length > 100 })"
check "intel formatDate helper" "JSON.stringify({ ok: typeof formatDate === 'function' && formatDate('2026-06-20T12:00:00') === '2026-06-20 12:00' })"

echo ""
if [[ $fail -eq 0 ]]; then
  echo "Result: $pass passed, $fail failed"
  exit 0
else
  echo "Result: $pass passed, $fail failed"
  exit 1
fi
