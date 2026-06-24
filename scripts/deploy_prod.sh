#!/usr/bin/env bash
# Deploy onboarding-dashboard to production without overwriting live data or config.
#
# NEVER rsync local data.db / .env / tokens to production.
# Usage: ./scripts/deploy_prod.sh
set -euo pipefail

REMOTE="${DEPLOY_REMOTE:-root@YOUR_SERVER_IP}"
REMOTE_DIR="${DEPLOY_DIR:-/opt/onboarding-dashboard}"
LOCAL_DIR="$(cd "$(dirname "$0")/.." && pwd)"
SSH_KEY="${DEPLOY_SSH_KEY:-$HOME/.ssh/volc-ecs-2.pem}"
RSYNC_SSH="ssh -i ${SSH_KEY} -o StrictHostKeyChecking=accept-new"

# Files that must never be pushed from laptop → production
RSYNC_EXCLUDES=(
  --exclude '.git/'
  --exclude '__pycache__/'
  --exclude '*.pyc'
  --exclude '.env'
  --exclude '.env.local'
  --exclude '.env.production'
  --exclude '.feishu_token.json'
  --exclude '.feishu_token.json.lock'
  --exclude '.feishu_token.json.tmp'
  --exclude '.auth_sessions.json'
  --exclude 'data.db'
  --exclude 'data.db-*'
  --exclude 'data.db.*'
  --exclude '*.db'
  --exclude '*.db-journal'
  --exclude '*.db-shm'
  --exclude '*.db-wal'
  --exclude 'data_recovered.db'
  --exclude 'onboarding.db'
  --exclude '.DS_Store'
  --exclude 'node_modules/'
  --exclude '.venv/'
  --exclude 'venv/'
  --exclude '.playwright-cli/'
)

# P = protect on receiver (never delete even if --delete were enabled)
RSYNC_FILTERS=(
  --filter='P data.db'
  --filter='P data.db-*'
  --filter='P data.db.*'
  --filter='P .env'
  --filter='P .feishu_token.json'
  --filter='P .feishu_token.json.lock'
  --filter='P .auth_sessions.json'
  --filter='P data_recovered.db'
  --filter='P onboarding.db'
)

remote_stat() {
  local relpath="$1"
  ssh -i "${SSH_KEY}" -o StrictHostKeyChecking=accept-new "${REMOTE}" \
    "f='${REMOTE_DIR}/${relpath}'; if [[ -f \"\$f\" ]]; then stat -c '%s:%Y' \"\$f\"; else echo '0:0'; fi"
}

echo "==> deploy ${LOCAL_DIR} -> ${REMOTE}:${REMOTE_DIR}"

if [[ -f "${LOCAL_DIR}/data.db" ]]; then
  echo "WARN: local data.db exists — excluded from rsync (prod DB will NOT be overwritten)"
fi

DB_BEFORE="$(remote_stat data.db)"
ENV_BEFORE="$(remote_stat .env)"
TOK_BEFORE="$(remote_stat .feishu_token.json)"
echo "==> protected files before:"
echo "    data.db            ${DB_BEFORE}"
echo "    .env               ${ENV_BEFORE}"
echo "    .feishu_token.json ${TOK_BEFORE}"

rsync -avz -e "${RSYNC_SSH}" \
  "${RSYNC_EXCLUDES[@]}" "${RSYNC_FILTERS[@]}" \
  "${LOCAL_DIR}/" "${REMOTE}:${REMOTE_DIR}/"

DB_AFTER="$(remote_stat data.db)"
ENV_AFTER="$(remote_stat .env)"
TOK_AFTER="$(remote_stat .feishu_token.json)"
echo "==> protected files after:"
echo "    data.db            ${DB_AFTER}"
echo "    .env               ${ENV_AFTER}"
echo "    .feishu_token.json ${TOK_AFTER}"

fail=0
if [[ "${DB_BEFORE}" != "0:0" && "${DB_BEFORE}" != "${DB_AFTER}" ]]; then
  echo "ERROR: data.db changed during deploy!"
  fail=1
fi
if [[ "${ENV_BEFORE}" != "0:0" && "${ENV_BEFORE}" != "${ENV_AFTER}" ]]; then
  echo "ERROR: .env changed during deploy!"
  fail=1
fi
if [[ "${TOK_BEFORE}" != "0:0" && "${TOK_BEFORE}" != "${TOK_AFTER}" ]]; then
  echo "ERROR: .feishu_token.json changed during deploy!"
  fail=1
fi
if [[ "$fail" -ne 0 ]]; then
  echo "Abort. Production data/config must never be overwritten by deploy."
  exit 1
fi

echo "==> restart onboarding-api"
ssh -i "${SSH_KEY}" -o StrictHostKeyChecking=accept-new "${REMOTE}" \
  "systemctl restart onboarding-api && systemctl is-active onboarding-api"

echo "==> update email sync cron + IDLE watcher"
ssh -i "${SSH_KEY}" -o StrictHostKeyChecking=accept-new "${REMOTE}" bash -s <<EOS
set -euo pipefail
cd ${REMOTE_DIR}
if [[ -f deploy/onboarding-email-sync.cron ]]; then
  cp deploy/onboarding-email-sync.cron /etc/cron.d/onboarding-email-sync
  chmod 644 /etc/cron.d/onboarding-email-sync
fi
if [[ -f deploy/onboarding-email-idle.service ]]; then
  cp deploy/onboarding-email-idle.service /etc/systemd/system/onboarding-email-idle.service
  systemctl daemon-reload
  systemctl enable --now onboarding-email-idle
  systemctl restart onboarding-email-idle
  echo "email-idle: \$(systemctl is-active onboarding-email-idle)"
fi
EOS

echo "==> update feishu cron (if template present)"
ssh -i "${SSH_KEY}" -o StrictHostKeyChecking=accept-new "${REMOTE}" \
  "if [[ -f ${REMOTE_DIR}/deploy/onboarding-feishu-sync.cron ]]; then \
     cp ${REMOTE_DIR}/deploy/onboarding-feishu-sync.cron /etc/cron.d/onboarding-feishu-sync && \
     chmod 644 /etc/cron.d/onboarding-feishu-sync; \
   fi"

echo "==> ensure calendar event API subscription"
ssh -i "${SSH_KEY}" -o StrictHostKeyChecking=accept-new "${REMOTE}" \
  "cd ${REMOTE_DIR} && set -a && . ./.env && set +a && \
   /usr/bin/python3 scripts/feishu_calendar_subscribe.py >> /var/log/onboarding-feishu-sync.log 2>&1 || true"

echo "==> reload nginx (Hermes iframe proxy)"
ssh -i "${SSH_KEY}" -o StrictHostKeyChecking=accept-new "${REMOTE}" bash -s <<EOS
set -euo pipefail
if [[ -f ${REMOTE_DIR}/deploy/nginx-onboarding.conf ]]; then
  cp ${REMOTE_DIR}/deploy/nginx-onboarding.conf /etc/nginx/sites-available/onboarding
  ln -sf /etc/nginx/sites-available/onboarding /etc/nginx/sites-enabled/onboarding
  nginx -t
  systemctl reload nginx
  echo "nginx: \$(curl -sS -o /dev/null -w '%{http_code}' http://127.0.0.1/_hermes/health)"
fi
EOS

echo "==> done — code updated; data.db / .env / tokens unchanged"
