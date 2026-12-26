#!/usr/bin/env bash
# Usage: release.sh <commit>. Returns to the previous commit if unhealthy.
set -euo pipefail
cd "$(dirname "$0")/.."
previous=$(git rev-parse HEAD)
git fetch -q origin
start() {
  git checkout -q --detach "$1"
  docker compose --profile app up -d --build --wait --wait-timeout 180
}
if start "$1"; then
  echo "released $1"
else
  echo "release of $1 failed; going back to $previous" >&2
  start "$previous"
  exit 1
fi
