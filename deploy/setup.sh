#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu VM. Usage: sudo bash setup.sh <repository url>
set -euo pipefail
command -v docker >/dev/null || curl -fsSL https://get.docker.com | sh
owner="${SUDO_USER:-root}"
usermod -aG docker "$owner"
apt-get install -y git >/dev/null
[ -d /opt/app/.git ] || git clone "$1" /opt/app
cd /opt/app
if [ ! -f .env ]; then
  secret() { openssl rand -hex 24; }
  printf 'POSTGRES_PASSWORD=%s\nAPPROVER_TOKENS=ayesha:%s,karim:%s\nOPENAI_API_KEY=\n' \
    "$(secret)" "$(secret)" "$(secret)" > .env
  chmod 600 .env
fi
chown -R "$owner:" /opt/app
echo "Now put your key in /opt/app/.env, then run:"
echo "  cd /opt/app && docker compose --profile app up -d --build --wait"
