#!/usr/bin/env bash
# Start the Legacy and Variant stacks.
set -euo pipefail

SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "======== WebTwoTower: run all ========"
bash "${SCRIPTS}/run_legacy.sh"
echo
bash "${SCRIPTS}/run_variant.sh"
echo
echo "======== ready ========"
echo "Legacy : http://localhost:10001/recommend/legacy"
echo "Variant: http://localhost:10002/recommend/v2-two-tower?session_id=demo-session-1"
echo "Next   : bash scripts/smoke_test.sh"
