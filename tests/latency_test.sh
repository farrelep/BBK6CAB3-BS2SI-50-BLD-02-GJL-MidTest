#!/usr/bin/env bash
# Measure server-side latency_ms with sequential single requests.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${HERE}/.." && pwd)"
LEGACY_URL="${LEGACY_URL:-http://localhost:10001}"
VARIANT_URL="${VARIANT_URL:-http://localhost:10002}"
SAMPLES="${SAMPLES:-10}"
SLA_MS="${SLA_MS:-50}"
STAMP="$(date +%Y%m%d_%H%M%S)"
OUT_DIR="${HERE}/results/latency_${STAMP}"
SESSION_WARM="latency-warm-${STAMP}"

POPULAR_JSON="${ROOT}/variant/artifacts/top_popular.json"
if [[ ! -f "${POPULAR_JSON}" ]]; then
  echo "[error] Missing ${POPULAR_JSON}. Run bash scripts/run_all.sh first."
  exit 1
fi
mkdir -p "${OUT_DIR}"

mapfile -t CLICK_PIDS < <(grep -oE '[0-9]+' "${POPULAR_JSON}" | head -n 3)
for PID in "${CLICK_PIDS[@]}"; do
  curl -fsS -X POST "${VARIANT_URL}/events/click" \
    -H "Content-Type: application/json" \
    -d "{\"user_session\":\"${SESSION_WARM}\",\"product_id\":${PID}}" >/dev/null
done

CSV="${OUT_DIR}/latency.csv"
echo "scenario,sample,latency_ms" > "${CSV}"

record() {
  local scenario="$1" i="$2" url="$3" value
  value="$(curl -fsS "${url}" | grep -oE '"latency_ms":[0-9.eE+-]+' | cut -d: -f2)"
  echo "${scenario},${i},${value}" >> "${CSV}"
}

for i in $(seq 1 "${SAMPLES}"); do
  record legacy "${i}" "${LEGACY_URL}/recommend/legacy"
  record variant_cold "${i}" "${VARIANT_URL}/recommend/v2-two-tower?session_id=latency-cold-${STAMP}-${i}"
  record variant_warm "${i}" "${VARIANT_URL}/recommend/v2-two-tower?session_id=${SESSION_WARM}"
done

awk -F, -v sla="${SLA_MS}" '
  NR > 1 {
    s = $1; v = $3 + 0
    if (!(s in n)) { order[++k] = s; min[s] = v; max[s] = v }
    n[s]++; sum[s] += v
    if (v < min[s]) min[s] = v
    if (v > max[s]) max[s] = v
  }
  END {
    printf "%-14s %8s %8s %8s  %s\n", "scenario", "avg_ms", "min_ms", "max_ms", "sla<" sla "ms"
    for (j = 1; j <= k; j++) {
      s = order[j]
      printf "%-14s %8.3f %8.3f %8.3f  %s\n", s, sum[s] / n[s], min[s], max[s], (max[s] < sla ? "PASS" : "FAIL")
    }
  }
' "${CSV}" | tee "${OUT_DIR}/SUMMARY.txt"

echo "Samples saved to ${CSV}"
