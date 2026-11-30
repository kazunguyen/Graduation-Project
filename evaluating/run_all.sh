#!/usr/bin/env bash
# Run every comparison for the official configuration (interaction penalty 1.0) and for the
# penalty-10 reference run that reproduces the 28/11 report. Run from the repository root, in WSL:
#     source ~/venv-lave/bin/activate && bash evaluating/run_all.sh
# Needs LAVE steps 6-8 for both penalties (LAVE/output/{test,rq23,test_pen10,rq23_pen10}).
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python}"
DOCX="${REPORT_DOCX:-/mnt/c/MY-FILES/LAB-THAY-THO/Bao_cao_GRACE_Ext20_Tuong_tac_ngu_canh_ma.docx}"
SCRIPTS="lave_vs_pqve lave_vs_b2 lave_vs_b0 pqve_vs_b2 pqve_vs_b0 b2_vs_b0 rq2_lave_vs_no_b2_flip rq2_lave_vs_no_b2_nolabel rq2_lave_vs_no_b2_rand rq3_lave_vs_b2_nocpg"

run_config() {  # tag step7_dir step8_dir
  local tag="$1" s7="$2" s8="$3" out="evaluating/results/$1"
  mkdir -p "$out/logs"
  extra=()
  [ -f "$DOCX" ] && extra=(--report-docx "$DOCX")
  echo "== $tag"
  printf '%s
' $SCRIPTS | xargs -P 8 -I{} sh -c     "$PY evaluating/{}.py --step7-dir $s7 --step8-dir $s8 --output-dir $out ${extra[*]:-} > $out/logs/{}.log 2>&1 || true"
  $PY evaluating/summarize.py --results-dir "$out"
}

# optional arguments pick the configurations (default: both): bash evaluating/run_all.sh pen10
CONFIGS="${*:-pen1 pen10}"
for c in $CONFIGS; do
  case "$c" in
    pen1)  run_config pen1  LAVE/output/test       LAVE/output/rq23 ;;
    pen10) run_config pen10 LAVE/output/test_pen10 LAVE/output/rq23_pen10 ;;
    *) echo "unknown configuration: $c" >&2; exit 2 ;;
  esac
done
