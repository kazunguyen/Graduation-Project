# Step 14 — external Reveal full cascade

Step 14 gộp pipeline external test vào một folder, nhưng vẫn giữ đúng
configuration đã freeze ở Step 01–13:

```text
14.00 Reveal audit/sealed labels
14.01 BGE + SimSBT + static features (GPU/Kaggle)
14.02 frozen pre-filter (Step 04/05)
14.03 routed GRACE units
14.04 resumable parallel three-view retrieval from Devign outer-train only
14.05 fresh GraphVerb/Joern v2 (`joern-parse --output` + `joern-export --format neo4jcsv`, fail-fast)
14.06 frozen GRACE execution contract
14.07 LLM requests
14.08 resumable Vertex/GRACE calls
14.09 execution traces
14.10 reliability features
14.11 frozen reliability + direct-flip policy (Step 09/13)
14.12 merge pre-filter/GRACE routes
14.13 one-time sealed-label evaluation
```

Run [01_cpu_full_external_reveal_pipeline.ipynb](notebooks/01_cpu_full_external_reveal_pipeline.ipynb)
top-to-bottom. Run [02_gpu_feature_materialization.ipynb](notebooks/02_gpu_feature_materialization.ipynb)
on Kaggle first, then copy its complete output folder back into local
`output/step_14_01_gpu_features_v1/`.

Current external-test audit result:

- Reveal source: 2,274 records.
- Excluded: 4 records from 2 duplicate code groups with contradictory labels.
- Remaining: 2,270 records; 2,042 safe and 228 vulnerable.
- Normalized code-hash overlap with current Devign manifest: 0.
- Reveal labels are separate from inference input; historical Reveal graphs and
  demonstrations are deliberately not copied.

The previous `step_14_05_graphverb_v1/` output is retained for audit only; do
not reuse its requests because every row contains a graph placeholder. The
corrected notebook writes `step_14_05_graphverb_v2/` and versioned downstream
artifacts (`step_14_06_execution_contract_v2/` through
`step_14_13_external_evaluation_v2/`).

To rerun only GraphVerb after a failed/interrupted run, keep the same notebook
kernel, execute the setup cells if needed, then execute Step 14.05 again. It
uses `--resume`: completed rows in `step_14_05_graphverb_v2/` are kept and only
pending rows are sent to Joern. After that execute Step 14.06/07 to regenerate
the contract and request list, inspect the request count, and only then set
`RUN_LLM=True` in Step 14.08. The old `v1` directories are never overwritten.

Equivalent command-line GraphVerb rerun (WSL path example):

```bash
python step_14_external_reveal_test/src/run_graphverb.py \
  --units step_14_external_reveal_test/output/step_14_03_grace_units_v1/step_14_03_grace_units.jsonl \
  --joern-parse "$JOERN_HOME/joern-parse" \
  --joern-export "$JOERN_HOME/joern-export" \
  --output step_14_external_reveal_test/output/step_14_05_graphverb_v2/step_14_05_graphverb.jsonl \
  --workers 2 --resume
```

Use the `.bat` pair when running native Windows; use `--workers 1` if Joern
processes exceed available RAM or the host cannot create worker processes.

After the merged v2 response file exists, execute the notebook's
**Step 14.09–12** cell and then the final **Step 14.13** cell. Those cells are
restart-safe: they reconstruct paths when run from a fresh kernel, reuse
completed CPU artifacts, and evaluate against the sealed Reveal labels with
`--resume`. They do not call Vertex again.

All generated output filenames begin with `step_14_xx_`. Each non-LLM runner
refuses an incompatible existing output; use `--resume` only with unchanged
inputs. Step 14.04 keeps atomic retrieval-shard checkpoints under
`_parallel_retrieval/`; it resumes completed query units after interruption.
Start it with two CPU workers and increase only when RAM permits. The LLM cell
is disabled by default and is the only Vertex/API-costing step. The final
evaluation cell is also disabled by default because it opens the sealed labels
and must be run only after artifacts are frozen.

For the Devign outer-test comparison, use
`../step_15_devign_holdout_benchmark/notebooks/01_devign_holdout_full_pipeline.ipynb`.
It reuses the frozen train-time artifacts and does not fit or tune on the
Devign test labels.
