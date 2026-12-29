#!/usr/bin/env bash
# Quick smoke test: legacy recommendations, then variant cold-start vs warm session.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LEGACY_URL="${LEGACY_URL:-http://localhost:10001}"
VARIANT_URL="${VARIANT_URL:-http://localhost:10002}"
# Fresh session per run so earlier clicks in Redis do not leak in
SESSION_ID="${SESSION_ID:-demo-session-$(date +%s)}"

POPULAR_JSON="${ROOT}/variant/artifacts/top_popular.json"
if [[ ! -f "${POPULAR_JSON}" ]]; then
  POPULAR_JSON="${ROOT}/legacy/artifacts/top_popular.json"
fi
if [[ ! -f "${POPULAR_JSON}" ]]; then
  echo "[error] top_popular.json not found. Run bash scripts/run_all.sh first."
  exit 1
fi

# Use product ids that exist in the FAISS index
mapfile -t CLICK_PIDS < <(grep -oE '[0-9]+' "${POPULAR_JSON}" | head -n 3)
if [[ ${#CLICK_PIDS[@]} -lt 1 ]]; then
  echo "[error] could not parse product ids from ${POPULAR_JSON}"
  exit 1
fi

echo "======== Legacy smoke ========"
echo "-- health"
curl -sS "${LEGACY_URL}/health"; echo
echo "-- recommend (static top popular)"
curl -sS "${LEGACY_URL}/recommend/legacy"; echo

echo
echo "======== Variant smoke ========"
echo "-- health"
curl -sS "${VARIANT_URL}/health"; echo
echo "-- session_id=${SESSION_ID}"

echo "-- cold-start recommend (expect fallback=true)"
curl -sS "${VARIANT_URL}/recommend/v2-two-tower?session_id=${SESSION_ID}"; echo

echo "-- sending clicks: ${CLICK_PIDS[*]}"
for PID in "${CLICK_PIDS[@]}"; do
  curl -sS -X POST "${VARIANT_URL}/events/click" \
    -H "Content-Type: application/json" \
    -d "{\"user_session\":\"${SESSION_ID}\",\"product_id\":${PID}}"
  echo
done

echo "-- warm recommend (expect fallback=false)"
curl -sS "${VARIANT_URL}/recommend/v2-two-tower?session_id=${SESSION_ID}"; echo

echo
echo "[ok] smoke test finished"
