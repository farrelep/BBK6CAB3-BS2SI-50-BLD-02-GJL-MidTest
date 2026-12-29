#!/usr/bin/env bash
# Stop both stacks (keeps volumes/artifacts)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "==> stopping legacy"
(cd "${ROOT}/legacy" && docker compose down) || true

echo "==> stopping variant"
(cd "${ROOT}/variant" && docker compose down) || true

echo "[ok] both stacks stopped"
