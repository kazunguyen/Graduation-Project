#!/usr/bin/env bash
# Execute the resumable Stage 03 GraphVerb workload on WSL ext4, not /mnt/c.
set -euo pipefail

WORKSPACE="/mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project/GRACE-with-filters"
RUN_ROOT="/home/yungn/grace-step07-graphverb"
SOURCE_UNITS="$WORKSPACE/step_07_grace_staged/output/devign/01_units/units.jsonl"
SOURCE_DIR="$WORKSPACE/step_07_grace_staged/src"
DESTINATION="$WORKSPACE/step_07_grace_staged/output/devign/03_graphverb/graphverb.jsonl"

if [[ ! -f "$SOURCE_UNITS" ]]; then
  echo "Missing Stage 01 units: $SOURCE_UNITS" >&2
  exit 2
fi

source "$WORKSPACE/.env"
JOERN_PARSE="$JOERN_HOME/joern-parse"
if [[ ! -x "$JOERN_PARSE" ]]; then
  echo "Missing executable Joern parser: $JOERN_PARSE" >&2
  exit 2
fi

mkdir -p "$RUN_ROOT/src" "$RUN_ROOT/tmp"
cp "$SOURCE_UNITS" "$RUN_ROOT/units.jsonl"
cp "$SOURCE_DIR/extract_graphverb_parallel.py" "$SOURCE_DIR/grace_v2_core.py" "$RUN_ROOT/src/"

# A notebook interruption can leave a valid partial JSONL on /mnt/c. Preserve
# it and let the ext4 runner resume from its completed execution_unit_ids.
expected_rows=$(wc -l < "$RUN_ROOT/units.jsonl")
workspace_rows=0
ext4_rows=0
if [[ -f "$DESTINATION" ]]; then workspace_rows=$(wc -l < "$DESTINATION"); fi
if [[ -f "$RUN_ROOT/graphverb.jsonl" ]]; then ext4_rows=$(wc -l < "$RUN_ROOT/graphverb.jsonl"); fi
if (( workspace_rows >= expected_rows || ext4_rows >= expected_rows )); then
    echo "GraphVerb output is already complete ($workspace_rows workspace rows; $ext4_rows ext4 rows; expected $expected_rows)." >&2
    exit 2
fi
if (( workspace_rows > ext4_rows )); then
  cp "$DESTINATION" "$RUN_ROOT/graphverb.jsonl"
  echo "Resuming newer workspace checkpoint: $workspace_rows/$expected_rows rows."
else
  echo "Resuming ext4 checkpoint: $ext4_rows/$expected_rows rows."
fi

export TMPDIR="$RUN_ROOT/tmp"
"/mnt/c/MY-FILES/LAB-THAY-THO/.venv/bin/python" "$RUN_ROOT/src/extract_graphverb_parallel.py" \
  --units "$RUN_ROOT/units.jsonl" \
  --joern-parse "$JOERN_PARSE" \
  --output "$RUN_ROOT/graphverb.jsonl" \
  --workers "${GRAPHVERB_WORKERS:-3}"

mkdir -p "$(dirname "$DESTINATION")"
cp -f "$RUN_ROOT/graphverb.jsonl" "$DESTINATION"
echo "Copied completed GraphVerb artifact to: $DESTINATION"
