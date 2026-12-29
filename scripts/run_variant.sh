#!/usr/bin/env bash
# Build, prepare artifacts, and start the Variant API (port 10002) with Redis.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CSV="${ROOT}/sample_ecommerce_500k.csv"

if [[ ! -f "${CSV}" ]]; then
  echo "[error] Missing CSV: ${CSV}"
  echo "        Place sample_ecommerce_500k.csv in the project root first."
  exit 1
fi

cd "${ROOT}/variant"

echo "==> [variant] docker compose build"
docker compose build

echo "==> [variant] data_prep.py (split + FAISS index + embeddings + top_popular fallback)"
docker compose run --rm api python data_prep.py

echo "==> [variant] starting service"
docker compose up -d

for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:10002/health" >/dev/null 2>&1; then
    curl -sS "http://127.0.0.1:10002/health"
    echo
    echo "[ok] Variant: http://localhost:10002 (Redis is internal only)"
    exit 0
  fi
  sleep 1
done

echo "[error] Variant API did not become healthy. Check: docker logs webtwotower-variant-api"
exit 1
