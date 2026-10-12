# Step 02 - Feature-store index and cache reuse audit

This step builds a train-ready **index**, not a model. Every usable Step 01 record receives static code features and references to reusable, label-free V1/V2 artifacts.

## Input

All files used by this step live below `input/devign/`:

| File | Role |
| --- | --- |
| `function.json` | Immutable raw Devign records. |
| `manifest.jsonl` | Step 01 record IDs, hashes, labels, and new split assignments. |
| `v2_step2_data.pkl` | Historical V2 code order needed to align cached vectors. |
| `v2_step5_bge.npz` | Historical BGE train/test vector matrices. |
| `v1_train_sbt.pkl`, `v1_test_sbt.pkl` | Historical label-free SimSBT candidates, kept for audit only. |
| `v2_step3_cpg.pkl` | Historical label-free CPG outputs for the old V2 test partition. |
| `v2_step7_retrieval.pkl` | Historical retrieval checkpoint, audited only. |

## Important provenance rule

BGE and CPG are code-derived and may be reused only after matching by `code_hash`. The available SimSBT files lack a historical code-order manifest for the old training partition, so this step deliberately does **not** consume them; Step 03 must regenerate SimSBT from the current manifest. Historical retrieval demonstrations are **not** reused: they were retrieved from an old train pool and can leak old split information. Step 04 must recompute retrieval for each new fold.

## Run

From `Graduation-Project/GRACE-with-filters`:

```powershell
py -3 step_02_feature_store/src/build_feature_index.py
```

Use `--overwrite` only to regenerate Step 02 outputs after changing its inputs or source code.

## Output

| File | Contents |
| --- | --- |
| `output/feature_index.jsonl` | Static feature vector and artifact reference fields for every Step 01 record. |
| `output/missing_artifacts.jsonl` | Per-record requirements for newly encoded BGE/SimSBT/CPG features. |
| `output/cache_reuse_summary.json` | Reuse coverage by artifact type and split. |
| `output/cache_provenance.json` | Rules that allow or prohibit each historical artifact. |

Step 03 will materialize missing embeddings/graph features and train the calibrated prefilter using this index.
