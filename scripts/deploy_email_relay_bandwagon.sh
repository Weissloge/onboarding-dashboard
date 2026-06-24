#!/usr/bin/env bash
# Deploy Gmail relay agent to bandwagon (US VPS). Domestic board ingests via EMAIL_RELAY_TOKEN.
set -euo pipefail

REMOTE="${RELAY_REMOTE:-bandwagon}"
REMOTE_DIR="${RELAY_DIR:-/opt/onboarding-email-relay}"
DOMESTIC="${DOMESTIC_REMOTE:-root@YOUR_SERVER_IP}"
DOMESTIC_DIR="${DOMESTIC_DIR:-/opt/onboarding-dashboard}"
DOMESTIC_KEY="${DOMESTIC_SSH_KEY:-$HOME/.ssh/volc-ecs-2.pem}"
LOCAL_DIR="$(cd "$(dirname "$0")/.." && pwd)"

RSYNC_EXCLUDES=(
  --exclude '.git/'
  --exclude '__pycache__/'
  --exclude '*.pyc'
  --exclude '.env'
  --exclude 'data.db'
  --exclude 'data.db-*'
  --exclude '.venv/'
  --exclude 'index.html'
)

echo "==> 1) ensure EMAIL_RELAY_TOKEN on domestic"
TOKEN="$(
  ssh -i "${DOMESTIC_KEY}" -o StrictHostKeyChecking=accept-new "${DOMESTIC}" bash -s <<'EOS'
set -euo pipefail
cd /opt/onboarding-dashboard
if grep -q '^EMAIL_GMAIL_RELAY_ENABLED=' .env 2>/dev/null; then
  sed -i 's/^EMAIL_GMAIL_RELAY_ENABLED=.*/EMAIL_GMAIL_RELAY_ENABLED=1/' .env
else
  echo 'EMAIL_GMAIL_RELAY_ENABLED=1' >> .env
fi
if grep -q '^EMAIL_RELAY_TOKEN=' .env 2>/dev/null; then
  grep '^EMAIL_RELAY_TOKEN=' .env | cut -d= -f2-
else
  TOKEN=$(openssl rand -hex 24)
  echo "EMAIL_RELAY_TOKEN=${TOKEN}" >> .env
  echo "$TOKEN"
fi
systemctl restart onboarding-api
EOS
)"

GMAIL_ENV="$(
  ssh -i "${DOMESTIC_KEY}" -o StrictHostKeyChecking=accept-new "${DOMESTIC}" \
    "grep -E '^EMAIL_GMAIL_' ${DOMESTIC_DIR}/.env || true"
)"

echo "==> 2) rsync relay code -> ${REMOTE}:${REMOTE_DIR}"
ssh -o StrictHostKeyChecking=accept-new "${REMOTE}" "mkdir -p ${REMOTE_DIR}/scripts ${REMOTE_DIR}/deploy"
rsync -avz "${RSYNC_EXCLUDES[@]}" \
  "${LOCAL_DIR}/email_client.py" \
  "${LOCAL_DIR}/email_relay.py" \
  "${LOCAL_DIR}/email_classifier.py" \
  "${LOCAL_DIR}/email_imap_idle.py" \
  "${LOCAL_DIR}/email_watch_runner.py" \
  "${LOCAL_DIR}/alert_service.py" \
  "${LOCAL_DIR}/gmail_push.py" \
  "${LOCAL_DIR}/feishu_notify.py" \
  "${LOCAL_DIR}/feishu_client.py" \
  "${LOCAL_DIR}/hermes_client.py" \
  "${LOCAL_DIR}/scripts/email_relay_agent.py" \
  "${LOCAL_DIR}/scripts/email_relay_idle_worker.py" \
  "${LOCAL_DIR}/scripts/email_idle_worker.py" \
  "${LOCAL_DIR}/scripts/gmail_push_worker.py" \
  "${LOCAL_DIR}/deploy/onboarding-email-relay-bandwagon.service" \
  "${LOCAL_DIR}/deploy/onboarding-email-relay-bandwagon.cron" \
  "${LOCAL_DIR}/requirements-email-push.txt" \
  "${REMOTE}:${REMOTE_DIR}/"

ssh -o StrictHostKeyChecking=accept-new "${REMOTE}" bash -s <<EOS
set -euo pipefail
mv -f ${REMOTE_DIR}/email_relay_agent.py ${REMOTE_DIR}/scripts/ 2>/dev/null || true
mv -f ${REMOTE_DIR}/email_relay_idle_worker.py ${REMOTE_DIR}/scripts/ 2>/dev/null || true
mv -f ${REMOTE_DIR}/email_idle_worker.py ${REMOTE_DIR}/scripts/ 2>/dev/null || true
mv -f ${REMOTE_DIR}/onboarding-email-relay-bandwagon.service ${REMOTE_DIR}/deploy/ 2>/dev/null || true
mv -f ${REMOTE_DIR}/onboarding-email-relay-bandwagon.cron ${REMOTE_DIR}/deploy/ 2>/dev/null || true
cat > ${REMOTE_DIR}/.env <<EOF
EMAIL_RELAY_URL=https://your-domain.example.com
EMAIL_RELAY_TOKEN=${TOKEN}
${GMAIL_ENV}
EOF
chmod 600 ${REMOTE_DIR}/.env
cp ${REMOTE_DIR}/deploy/onboarding-email-relay-bandwagon.service /etc/systemd/system/onboarding-email-relay.service
cp ${REMOTE_DIR}/deploy/onboarding-email-relay-bandwagon.cron /etc/cron.d/onboarding-email-relay
chmod 644 /etc/cron.d/onboarding-email-relay
systemctl daemon-reload
systemctl enable --now onboarding-email-relay
systemctl restart onboarding-email-relay
echo "service: \$(systemctl is-active onboarding-email-relay)"
cd ${REMOTE_DIR} && set -a && . ./.env && set +a && /usr/bin/python3 scripts/email_relay_agent.py
EOS

echo "==> done"
