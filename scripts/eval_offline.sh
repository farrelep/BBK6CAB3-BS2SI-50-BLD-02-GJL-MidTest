#!/usr/bin/env bash
# Offline HR@10 / NDCG@10 for each service, using its artifacts/ folder.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ ! -f "${ROOT}/sample_ecommerce_500k.csv" ]]; then
  echo "[error] Missing CSV: ${ROOT}/sample_ecommerce_500k.csv"
  exit 1
fi

echo "======== Legacy offline eval ========"
(cd "${ROOT}/legacy" && docker compose run --rm api python eval_offline.py)

echo
echo "======== Variant offline eval ========"
(cd "${ROOT}/variant" && docker compose run --rm api python eval_offline.py)
