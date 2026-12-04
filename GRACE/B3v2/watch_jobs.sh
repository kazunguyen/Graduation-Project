#!/bin/bash
# usage: watch_jobs.sh SPLIT "account:arm:dataset" ...   exits when all COMPLETE or any ERROR/CANCEL
split=$1; shift
while true; do
  done_n=0; bad=0; summary=""
  for j in "$@"; do
    IFS=: read acc arm ds <<< "$j"
    st=$(python kaggle_ops.py status $acc $arm $split $ds 2>&1 | tail -1 | sed 's/.*KernelWorkerStatus\.//; s/".*//')
    summary="$summary $arm/$ds=$st"
    case "$st" in COMPLETE) done_n=$((done_n+1));; ERROR|CANCEL*) bad=1;; esac
  done
  echo "$(date +%H:%M) $summary"
  [ $bad = 1 ] && { echo "FAILURE"; exit 1; }
  [ $done_n -eq $# ] && { echo "ALL COMPLETE"; exit 0; }
  sleep 600
done
