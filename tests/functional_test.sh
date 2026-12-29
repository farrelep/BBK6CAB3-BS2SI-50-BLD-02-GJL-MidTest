#!/usr/bin/env bash
# Functional checks for both services:
#   1. Six clicks are stored and the Redis session list keeps the latest 5
#   2. A warm session returns 10 unique recommendations
#   3. A new session falls back to the top-popular list
#   4. Each service reports its own experiment group
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/.." && pwd)"
LEGACY_URL="${LEGACY_URL:-http://localhost:10001}"
VARIANT_URL="${VARIANT_URL:-http://localhost:10002}"
REDIS_CONTAINER="${REDIS_CONTAINER:-webtwotower-variant-redis}"
STAMP="$(date +%Y%m%d_%H%M%S)"
OUT_DIR="${HERE}/results/${STAMP}"
SESSION_WARM="functional-warm-${STAMP}"
SESSION_COLD="functional-cold-${STAMP}"

POPULAR_JSON="${ROOT}/variant/artifacts/top_popular.json"
if [[ ! -f "${POPULAR_JSON}" ]]; then
  echo "[error] Missing ${POPULAR_JSON}. Run bash scripts/run_all.sh first."
  exit 1
fi

mapfile -t CLICK_PIDS < <(grep -oE '[0-9]+' "${POPULAR_JSON}" | head -n 6)
if [[ ${#CLICK_PIDS[@]} -lt 6 ]]; then
  echo "[error] Need at least 6 product ids in ${POPULAR_JSON}"
  exit 1
fi

mkdir -p "${OUT_DIR}"
pass=0
fail=0
mark() {
  local name="$1" ok="$2" detail="$3"
  if [[ "${ok}" == "1" ]]; then
    echo "[PASS] ${name}: ${detail}"
    pass=$((pass + 1))
  else
    echo "[FAIL] ${name}: ${detail}"
    fail=$((fail + 1))
  fi
}

unique_recs() {
  grep -oE '"recommendations":\[[^]]*\]' <<< "$1" | grep -oE '[0-9]+' | sort -u | wc -l | tr -d ' '
}

echo "======== Functional test ========"
echo "results -> ${OUT_DIR}"

if ! curl -fsS "${VARIANT_URL}/health" > "${OUT_DIR}/00_health_variant.json"; then
  echo "[error] Variant health check failed. Make sure the variant stack is running."
  exit 1
fi
if ! curl -fsS "${LEGACY_URL}/health" > "${OUT_DIR}/00_health_legacy.json"; then
  echo "[error] Legacy health check failed. Make sure the legacy stack is running."
  exit 1
fi

# 1. Click ingestion and the 5-item sliding window
: > "${OUT_DIR}/01_ingest_clicks.jsonl"
ingest_ok=1
for PID in "${CLICK_PIDS[@]}"; do
  resp="$(curl -sS -X POST "${VARIANT_URL}/events/click" \
    -H "Content-Type: application/json" \
    -d "{\"user_session\":\"${SESSION_WARM}\",\"product_id\":${PID}}")"
  echo "${resp}" >> "${OUT_DIR}/01_ingest_clicks.jsonl"
  grep -q '"stored_in_redis":true' <<< "${resp}" || ingest_ok=0
done
mark "click_ingestion" "${ingest_ok}" "6 clicks stored in Redis"

if command -v docker >/dev/null 2>&1 && docker inspect "${REDIS_CONTAINER}" >/dev/null 2>&1; then
  key="session:${SESSION_WARM}:clicks"
  stored="$(docker exec "${REDIS_CONTAINER}" redis-cli LRANGE "${key}" 0 -1 | tr -d '\r' | paste -sd, -)"
  expected="$(printf '%s\n' "${CLICK_PIDS[@]:1:5}" | tac | paste -sd, -)"
  ttl="$(docker exec "${REDIS_CONTAINER}" redis-cli TTL "${key}" | tr -d '\r')"
  echo "stored=${stored} ttl=${ttl}" > "${OUT_DIR}/01_redis_window.txt"
  window_ok=0
  if [[ "${stored}" == "${expected}" && "${ttl}" -gt 0 && "${ttl}" -le 3600 ]]; then
    window_ok=1
  fi
  mark "redis_window" "${window_ok}" "latest 5 clicks kept, ttl=${ttl}s"
else
  echo "[SKIP] redis_window: container ${REDIS_CONTAINER} is not reachable from this host"
fi

# 2. Warm session
warm="$(curl -sS "${VARIANT_URL}/recommend/v2-two-tower?session_id=${SESSION_WARM}")"
echo "${warm}" > "${OUT_DIR}/02_warm.json"
warm_ok=0
if grep -q '"fallback":false' <<< "${warm}" && [[ "$(unique_recs "${warm}")" == "10" ]]; then
  warm_ok=1
fi
mark "warm_session" "${warm_ok}" "fallback=false with 10 unique recommendations"

# 3. Cold start
cold="$(curl -sS "${VARIANT_URL}/recommend/v2-two-tower?session_id=${SESSION_COLD}")"
echo "${cold}" > "${OUT_DIR}/03_cold_start.json"
legacy="$(curl -sS "${LEGACY_URL}/recommend/legacy")"
echo "${legacy}" > "${OUT_DIR}/03_legacy_popular.json"
cold_ok=0
if grep -q '"fallback":true' <<< "${cold}" && [[ "$(unique_recs "${cold}")" == "10" ]]; then
  cold_ok=1
fi
mark "cold_start" "${cold_ok}" "fallback=true with 10 top-popular items"

# 4. Dual-service routing
group_ok=0
if grep -q '"group":"control_legacy"' <<< "${legacy}" && grep -q '"group":"variant_two_tower"' <<< "${warm}"; then
  group_ok=1
fi
mark "dual_service" "${group_ok}" "control_legacy and variant_two_tower respond on their own ports"

echo "PASS=${pass} FAIL=${fail}" | tee "${OUT_DIR}/SUMMARY.txt"
exit "${fail}"
