#!/usr/bin/env bash
# Supervised anchors, P_pre / P_post(B2), repair-harm table and routing, then the summary tables.
# Run from the repository root, in WSL:
#     source ~/venv-lave/bin/activate && bash Complementarity/run_all.sh
# Needs LAVE step 1 (LAVE/input/sup_inputs), PQVE steps 4, 6, 7 (PQVE/output) and the frozen labels table.
# Output folders must be new or empty: remove Complementarity/output and Complementarity/results to rerun.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python}"
$PY Complementarity/step1_train_anchors.py --output-dir Complementarity/output/anchors
$PY Complementarity/step2_fit_pre_post.py --output-dir Complementarity/output/pre_post
$PY Complementarity/step3_evaluate.py
$PY Complementarity/summarize.py
