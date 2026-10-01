# Step 07 - Five-fold OOF GRACE V2 execution

Step 7 produces the leakage-safe GRACE predictions needed for the reliability
model. Every outer-train `code_hash` is held out in exactly one fold. Its
retrieval demonstrations come only from the other four folds.

## Frozen behavior

- GRACE V2 CoT + GraphVerb from Step 6;
- BGE semantic, BM25 lexical, and SimSBT syntactic retrieval fused by weighted
  RRF, then MMR selection;
- two vulnerable plus two non-vulnerable demonstrations (`k=4` total);
- one Vertex AI call per execution unit, `temperature=0`;
- no GEPA, DSPy, prompt search, or self-consistency;
- Joern/LLM failures produce an explicit trace row rather than a silent label.

The pre-filter is intentionally bypassed in this OOF phase. Reliability
training needs a GRACE correctness label for every outer-train group. The
frozen pre-filter policy is applied later only for the cascade validation/test
and real batch routing.

## Cost warning

The full run has **21,723 unique code-hash units**, therefore up to 21,723
Vertex LLM calls plus local Joern extraction. Start with a ten-unit, single
fold pilot. The runner has no side effect unless `--execute` is supplied, and
it refuses a full run without `--confirm-full-oof-run`.

## Prepare local input

From `GRACE-with-filters` in WSL, use the existing Step 03 input and download
only its generated artifacts:

```bash
source .env.gcloud
source .env
mkdir -p step_07_oof_grace/input/step03_artifacts

gcloud storage cp "$STEP03_OUTPUT_URI/artifacts/bge_vectors.npy" \
  step_07_oof_grace/input/step03_artifacts/bge_vectors.npy
gcloud storage cp "$STEP03_OUTPUT_URI/artifacts/simsbt.jsonl" \
  step_07_oof_grace/input/step03_artifacts/simsbt.jsonl
gcloud storage cp "$STEP03_OUTPUT_URI/artifacts/manifest_order.jsonl" \
  step_07_oof_grace/input/step03_artifacts/manifest_order.jsonl

python -m pip install -r step_07_oof_grace/requirements.txt
```

This project already defines the shared Joern installation in `.env`:

```bash
JOERN_HOME=/home/yungn/tools/joern/y/joern-cli
```

After `source .env`, the runner automatically uses
`$JOERN_HOME/joern-parse`; no `--joern-parse` flag is needed. The Step 7
runner calls Vertex AI from your existing authenticated WSL environment; it
does not need a GPU or a Vertex Custom Job.

## Dry run (no Joern, retrieval, or LLM call)

```bash
python step_07_oof_grace/src/run_oof_grace.py \
  --contract step_06_grace_contract/output/devign_oof_contract/contract/grace_execution_contract.json \
  --execution-manifest step_06_grace_contract/output/devign_oof_contract/artifacts/oof_execution_manifest.jsonl \
  --label-manifest step_06_grace_contract/output/devign_oof_contract/artifacts/oof_label_manifest.jsonl \
  --output-dir step_07_oof_grace/output/devign_oof_grace_v2_plan
```

## Ten-unit, one-fold pilot

```bash
python step_07_oof_grace/src/run_oof_grace.py \
  --contract step_06_grace_contract/output/devign_oof_contract/contract/grace_execution_contract.json \
  --execution-manifest step_06_grace_contract/output/devign_oof_contract/artifacts/oof_execution_manifest.jsonl \
  --label-manifest step_06_grace_contract/output/devign_oof_contract/artifacts/oof_label_manifest.jsonl \
  --function-json step_03_prefilter_features/input/devign/function.json \
  --manifest-order step_07_oof_grace/input/step03_artifacts/manifest_order.jsonl \
  --bge-vectors step_07_oof_grace/input/step03_artifacts/bge_vectors.npy \
  --simsbt step_07_oof_grace/input/step03_artifacts/simsbt.jsonl \
  --output-dir step_07_oof_grace/output/devign_oof_grace_v2 \
  --execute --fold 0 --max-units 10
```

Check `output/.../traces/grace_oof_traces.jsonl` before continuing. Resume is
automatic: the runner skips completed `execution_unit_id` values and reuses a
response only when the full Step 6 cache key matches. It also records the
Joern executable SHA-256 and refuses to mix GraphVerb cache entries from a
different Joern binary.

## Full OOF run

Only after the pilot looks correct:

```bash
python step_07_oof_grace/src/run_oof_grace.py \
  --contract step_06_grace_contract/output/devign_oof_contract/contract/grace_execution_contract.json \
  --execution-manifest step_06_grace_contract/output/devign_oof_contract/artifacts/oof_execution_manifest.jsonl \
  --label-manifest step_06_grace_contract/output/devign_oof_contract/artifacts/oof_label_manifest.jsonl \
  --function-json step_03_prefilter_features/input/devign/function.json \
  --manifest-order step_07_oof_grace/input/step03_artifacts/manifest_order.jsonl \
  --bge-vectors step_07_oof_grace/input/step03_artifacts/bge_vectors.npy \
  --simsbt step_07_oof_grace/input/step03_artifacts/simsbt.jsonl \
  --output-dir step_07_oof_grace/output/devign_oof_grace_v2 \
  --execute --confirm-full-oof-run
```

Do not add `--overwrite` when resuming a run: it would delete the trace/cache.

## Ten shards, memory-bounded local concurrency

The full run is divided deterministically into ten disjoint shards based on
`execution_unit_id`; each contains about one tenth of the 21,723 units. Each
shard writes to its own `output/.../shards/shard_XX_of_10/` directory, avoiding
concurrent JSONL writes and allowing independent resume. Vertex requests are
retried up to five times with exponential backoff.

Do **not** keep all ten workers live on this WSL machine: every worker builds
large BM25/FAISS retrieval indexes, and ten simultaneous copies exhaust RAM.
The launcher therefore queues ten shards but runs **two workers at a time** by
default. This still overlaps slow LLM calls while keeping memory bounded.

First stop the old one-process full run with `Ctrl+C`. It has already written
completed rows to the legacy trace. The ten shards recognize those rows and do
not call the LLM for them again.

```bash
source .env.gcloud
source .env
bash step_07_oof_grace/run_10_shards.sh
```

After a stable run, try three concurrent workers only if WSL has enough free
RAM; do not jump straight back to ten:

```bash
MAX_PARALLEL=3 bash step_07_oof_grace/run_10_shards.sh
```

If the default launcher is already running two workers and more RAM is now
available, add two specific queued shards without stopping those workers:

```bash
bash step_07_oof_grace/run_selected_shards.sh 2 3
```

The runner takes a non-blocking file lock per shard. When the original queued
launcher later reaches shard 2 or 3, it sees that the requested worker owns
the shard and exits without duplicate calls. Do not request shard `0` or `1`,
because the default launcher already started them.

Monitor the ten workers from a second terminal:

```bash
tail -f step_07_oof_grace/output/devign_oof_grace_v2/logs/shard_00_of_10.log
```

To see the last completed record of every shard at once:

```bash
for f in step_07_oof_grace/output/devign_oof_grace_v2/logs/shard_*_of_10.log; do
  printf '%s: ' "$(basename "$f")"
  tail -n 1 "$f"
done
```

Do not use `--overwrite` to resume. Run the same launcher again; each worker
loads all existing shard and legacy traces, then processes only its missing
unit IDs. The default two live workers limit Joern/RAM pressure; retry logic
handles temporary Vertex throttling automatically.

Once all ten scripts exit with status `0`, merge and validate the traces for
the next step:

```bash
python step_07_oof_grace/src/merge_shard_traces.py \
  --execution-manifest step_06_grace_contract/output/devign_oof_contract/artifacts/oof_execution_manifest.jsonl \
  --run-root step_07_oof_grace/output/devign_oof_grace_v2
```

The merged, validated OOF trace is written to
`step_07_oof_grace/output/devign_oof_grace_v2/merged/traces/grace_oof_traces.jsonl`.
