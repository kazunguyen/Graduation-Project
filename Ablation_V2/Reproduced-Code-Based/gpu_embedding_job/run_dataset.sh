#!/usr/bin/env bash
set -uo pipefail
cd "$HOME/grace-codet5-task"
dataset="$1"
case "$dataset" in devign|reveal) ;; *) exit 2 ;; esac
.venv/bin/python -u input/gpu_worker.py "$dataset"
result=$?
printf '%s\n' "$result" > "logs/$dataset.exit.tmp"
mv "logs/$dataset.exit.tmp" "logs/$dataset.exit"
exit "$result"
