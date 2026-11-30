#!/usr/bin/env bash
# Score the 47-column LAVE (no interaction products) and evaluate it against LAVE and PQVE.
# Run from the repository root, in WSL:
#     source ~/venv-lave/bin/activate && bash LAVE_Ablations/run_all.sh [pen1] [pen10]
# Needs LAVE steps 4, 6, 7 (LAVE/output/{matrices,test,test_pen10}) and PQVE steps 6, 7 (PQVE/output).
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python}"
LABELS=ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet

run_config() {  # tag step7_dir
  local tag="$1" s7="$2" out="LAVE_Ablations/output/$1" res="LAVE_Ablations/results/$1"
  echo "== $tag"
  $PY LAVE_Ablations/step1_score_no_interactions.py --matrix-dir LAVE/output/matrices --labels "$LABELS" \
    --step7-dir "$s7" --output-dir "$out/ABL_no_interaction_products"
  mkdir -p "$res"
  for n in lave_vs_no_interactions no_interactions_vs_pqve; do
    $PY "LAVE_Ablations/evaluate_$n.py" --step7-dir "$s7" --step8-dir "$out" --output-dir "$res"
  done
  $PY LAVE_Ablations/export_benchmark.py --config "$tag"
}

CONFIGS="${*:-pen1}"
for c in $CONFIGS; do
  case "$c" in
    pen1)  run_config pen1  LAVE/output/test ;;
    pen10) run_config pen10 LAVE/output/test_pen10 ;;
    *) echo "unknown configuration: $c (use pen1 or pen10)" >&2; exit 2 ;;
  esac
done
