#!/usr/bin/env bash
# Build, prepare artifacts, and start the Legacy API on port 10001.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CSV="${ROOT}/sample_ecommerce_500k.csv"

if [[ ! -f "${CSV}" ]]; then
  echo "[error] Missing CSV: ${CSV}"
  echo "        Place sample_ecommerce_500k.csv in the project root first."
  exit 1
fi

cd "${ROOT}/legacy"

echo "==> [legacy] docker compose build"
docker compose build

echo "==> [legacy] data_prep.py (train/test split + top_popular.json)"
docker compose run --rm api python data_prep.py

echo "==> [legacy] starting service"
docker compose up -d

for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:10001/health" >/dev/null 2>&1; then
    curl -sS "http://127.0.0.1:10001/health"
    echo
    echo "[ok] Legacy: http://localhost:10001"
    exit 0
  fi
  sleep 1
done

echo "[error] Legacy API did not become healthy. Check: docker logs webtwotower-legacy-api"
exit 1
