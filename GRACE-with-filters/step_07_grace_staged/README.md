# Step 07 — staged GRACE inference

This replaces the archived per-function runner.  It materializes one artifact
for each GRACE operation across the entire usable Devign manifest (about 27k
records), then consumes that artifact in the next operation.  Exact duplicate
functions remain one execution unit and carry `member_record_ids`, so their
prediction is computed once and can be expanded back to every raw record.

## Leakage-safe retrieval scope

`01_prepare_units` retains all train, validation, and test records.

- Outer-train units receive deterministic five-fold IDs. Their demos may only
  come from other outer-train folds (OOF).
- Validation and test units retrieve only from outer-train units.
- A query's own `code_hash` is never an eligible demonstration.

This preserves the OOF requirement for the reliability model while allowing
every later stage to process the full dataset in a batch.

## Artifacts and execution order

| Stage | Environment | Input | Output |
|---|---|---|---|
| 01 prepare units | CPU notebook | immutable manifest + function JSON + BGE order | `01_units/units.jsonl` |
| 02 retrieve demos | Kaggle GPU notebook | units + BGE vectors + SimSBT | `02_retrieval/retrieval_candidates.jsonl` |
| 03 GraphVerb | CPU notebook / Joern | units | `03_graphverb/graphverb.jsonl` |
| 04 build requests | CPU notebook | units + candidates + GraphVerb | `04_llm_requests/llm_requests.jsonl` |
| 05 call LLM | separate Python script | requests | `05_llm_responses/responses.shard_*.jsonl` |
| 06 parse + validate | CPU notebook | requests + responses | `06_predictions/grace_predictions.jsonl` |

The LLM caller is deliberately a separate script: it can be sharded and
resumed without rebuilding retrieval indexes or rerunning Joern.

## Notebooks

- `notebooks/01_cpu_staged_grace.ipynb` is the CPU-controlled pipeline and
  contains commands for stages 01, 03, 04, and 06.
- `notebooks/02_kaggle_gpu_retrieval.ipynb` runs stage 02 on Kaggle. Upload or
  attach the files listed below; download its single output artifact afterwards.

### Exact Kaggle uploads for Stage 02

Create two Kaggle datasets (or attach equivalent private datasets) with this
exact layout:

```text
grace-step07-input/
├── units.jsonl          # output/devign/01_units/units.jsonl
├── bge_vectors.npy      # input/step03/bge_vectors.npy
└── simsbt.jsonl         # input/step03/simsbt.jsonl

grace-step07-code/
└── build_retrieval_candidates_gpu.py
```

The first dataset is about 487 MB before compression. The code file is from
`step_07_grace_staged/src/`. Attach both datasets in Kaggle; they appear
as `/kaggle/input/grace-step07-input/` and `/kaggle/input/grace-step07-code/`.
Do not upload `function.json`, Joern, GraphVerb output, the old Step 07 folder,
or LLM responses for this retrieval stage. The builder requires a Kaggle GPU
and refuses to silently fall back to CPU dense retrieval. It checkpoints after
every 256 queries and resumes from the existing output JSONL.

No notebook calls the LLM automatically.

## LLM-only command shape

After Stage 04, use a dedicated output file per concurrent caller:

```bash
source .env.gcloud
```

```bash
python src/run_llm_requests.py \
  --requests output/devign/04_llm_requests/llm_requests.jsonl \
  --output output/devign/05_llm_responses/responses.shard_00_of_04.jsonl \
  --shard-count 4 --shard-index 0 --execute
```

Run the same command with shard indexes `1`, `2`, and `3` in other terminals.
Each shard is stable by request ID. Re-running a shard reads its own output and
only calls missing request IDs.

## Inputs

The CPU notebook uses these existing artifacts:

- `../step_03_prefilter_features/input/devign/manifest.jsonl`
- `../step_03_prefilter_features/input/devign/function.json`
- Step 03 `manifest_order.jsonl`, `bge_vectors.npy`, and `simsbt.jsonl`

The latter three can be downloaded from the existing Step 03 GCS output as in
the archived Step 07 README. Paths are configured in the first notebook cell.
