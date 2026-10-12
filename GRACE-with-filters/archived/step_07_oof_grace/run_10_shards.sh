#!/usr/bin/env bash
# Run ten isolated, resumable Step 7 workers on the local WSL machine.
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

NUM_SHARDS="${NUM_SHARDS:-10}"
MAX_PARALLEL="${MAX_PARALLEL:-2}"
OUTPUT_DIR="${OUTPUT_DIR:-step_07_oof_grace/output/devign_oof_grace_v2}"
PYTHON_BIN="${PYTHON_BIN:-python}"
LOG_DIR="$OUTPUT_DIR/logs"
mkdir -p "$LOG_DIR"

if [[ ! "$NUM_SHARDS" =~ ^[1-9][0-9]*$ ]]; then
  echo "NUM_SHARDS must be a positive integer." >&2
  exit 2
fi
if [[ ! "$MAX_PARALLEL" =~ ^[1-9][0-9]*$ ]] || (( MAX_PARALLEL > NUM_SHARDS )); then
  echo "MAX_PARALLEL must be a positive integer no greater than NUM_SHARDS." >&2
  exit 2
fi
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
cleanup() {
  echo "Stopping launched shard workers..." >&2
  kill "${pids[@]}" 2>/dev/null || true
}
trap cleanup INT TERM

active=0
status=0
for ((shard = 0; shard < NUM_SHARDS; shard++)); do
  log="$LOG_DIR/shard_$(printf '%02d' "$shard")_of_$(printf '%02d' "$NUM_SHARDS").log"
  "$PYTHON_BIN" "${common_args[@]}" --shard-index "$shard" >"$log" 2>&1 &
  pid="$!"
  pids+=("$pid")
  echo "Started shard $shard/$((NUM_SHARDS - 1)): pid=$pid, log=$log"
  active=$((active + 1))
  if (( active >= MAX_PARALLEL )); then
    if ! wait -n; then
      status=1
    fi
    active=$((active - 1))
  fi
done

while (( active > 0 )); do
  if ! wait -n; then
    status=1
  fi
  active=$((active - 1))
done
exit "$status"
