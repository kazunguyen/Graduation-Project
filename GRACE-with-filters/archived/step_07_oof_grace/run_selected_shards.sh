#!/usr/bin/env bash
# Add specific Step 7 shards while the queued launcher is already running.
set -euo pipefail

if (( $# == 0 )); then
  echo "Usage: bash step_07_oof_grace/run_selected_shards.sh SHARD_INDEX [SHARD_INDEX ...]" >&2
  exit 2
fi

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

NUM_SHARDS="${NUM_SHARDS:-10}"
OUTPUT_DIR="${OUTPUT_DIR:-step_07_oof_grace/output/devign_oof_grace_v2}"
PYTHON_BIN="${PYTHON_BIN:-python}"
LOG_DIR="$OUTPUT_DIR/logs"
mkdir -p "$LOG_DIR"

if [[ -z "${GCP_PROJECT_ID:-}" || -z "${JOERN_HOME:-}" ]]; then
  echo "Run 'source .env.gcloud' and 'source .env' before this launcher." >&2
  exit 2
fi

common_args=(
  step_07_oof_grace/src/run_oof_grace.py
  --contract step_06_grace_contract/output/devign_oof_contract/contract/grace_execution_contract.json
  --execution-manifest step_06_grace_contract/output/devign_oof_contract/artifacts/oof_execution_manifest.jsonl
  --label-manifest step_06_grace_contract/output/devign_oof_contract/artifacts/oof_label_manifest.jsonl
  --function-json step_03_prefilter_features/input/devign/function.json
  --manifest-order step_07_oof_grace/input/step03_artifacts/manifest_order.jsonl
  --bge-vectors step_07_oof_grace/input/step03_artifacts/bge_vectors.npy
  --simsbt step_07_oof_grace/input/step03_artifacts/simsbt.jsonl
  --output-dir "$OUTPUT_DIR"
  --execute --confirm-full-oof-run
  --num-shards "$NUM_SHARDS"
)

pids=()
for shard in "$@"; do
  if [[ ! "$shard" =~ ^[0-9]+$ ]] || (( shard >= NUM_SHARDS )); then
    echo "Invalid shard index '$shard'; expected an integer in [0, $((NUM_SHARDS - 1))]." >&2
    exit 2
  fi
  log="$LOG_DIR/manual_shard_$(printf '%02d' "$shard")_$(date -u +%Y%m%dT%H%M%SZ).log"
  "$PYTHON_BIN" "${common_args[@]}" --shard-index "$shard" >"$log" 2>&1 &
  pids+=("$!")
  echo "Started requested shard $shard: pid=$!, log=$log"
done

status=0
for pid in "${pids[@]}"; do
  if ! wait "$pid"; then
    status=1
  fi
done
exit "$status"
