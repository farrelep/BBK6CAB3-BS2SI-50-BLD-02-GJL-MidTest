#!/usr/bin/env bash
# Capture two snapshots of container CPU and memory usage.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT_DIR="${HERE}/results/docker_stats_$(date +%Y%m%d_%H%M%S)"
INTERVAL="${INTERVAL:-5}"
mkdir -p "${OUT_DIR}"

CONTAINERS=(
  webtwotower-legacy-api
  webtwotower-variant-api
  webtwotower-variant-redis
)

echo "== docker ps ==" | tee "${OUT_DIR}/ps.txt"
docker ps --filter "name=webtwotower" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}" | tee -a "${OUT_DIR}/ps.txt"

for n in 1 2; do
  echo
  echo "== docker stats snapshot ${n} ==" | tee "${OUT_DIR}/stats_${n}.txt"
  docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}" \
    "${CONTAINERS[@]}" | tee -a "${OUT_DIR}/stats_${n}.txt"
  if [[ "${n}" == "1" ]]; then
    sleep "${INTERVAL}"
  fi
done

echo
echo "Snapshots saved to ${OUT_DIR}"
