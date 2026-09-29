# Step 03 - Materialize pre-filter features

Step 03 creates the feature artifacts required by the **pre-filter** placed before GRACE. It does not train a classifier and it does not create retrieval demonstrations.

The pre-filter uses three views that are available before a GRACE/LLM call:

1. static lexical and syntactic counts from Step 02;
2. BGE-Code embeddings; and
3. tree-sitter SimSBT AST sequences.

CPG is intentionally excluded here. Joern extraction is expensive and belongs after routing: only records that the pre-filter sends to GRACE should need a fresh CPG. This preserves the latency/cost advantage of the cascade.

## Input

`input/devign/` is self-contained and contains only the data needed by this step:

| File | Purpose |
| --- | --- |
| `function.json` | Raw immutable Devign source records. |
| `manifest.jsonl` | Current split assignments from Step 01. |
| `feature_index.jsonl` | Static features and audited BGE cache references from Step 02. |
| `v2_step2_data.pkl`, `v2_step5_bge.npz` | Historical, label-free BGE cache used only after `code_hash` alignment. |

## Commands

First run the dependency-free audit. It writes a plan and verifies every Step 02 reference without downloading a model:

```powershell
py -3 step_03_prefilter_features/src/materialize_prefilter_features.py --dry-run
```

Step 02 already verified every cache reference by `code_hash`. For an independent, slower re-verification of all raw and historical code strings, add `--verify-hashes` to either command.

Install the optional encoder/parser dependencies in the project's environment, then materialize the missing vectors and all SimSBT sequences:

```powershell
py -3 -m pip install -r step_03_prefilter_features/requirements.txt
py -3 step_03_prefilter_features/src/materialize_prefilter_features.py --execute
```

`--execute` downloads `BAAI/bge-code-v1` if it is not already cached. It only encodes the records not found in the audited historical BGE cache. Use `--overwrite` solely when regenerating this step's artifacts.

## Output

| File | Contents |
| --- | --- |
| `output/reports/materialization_plan.json` | Counts, dependency status, and required work before execution. |
| `output/artifacts/manifest_order.jsonl` | Canonical artifact order: `record_id`, `code_hash`, split, and target. |
| `output/artifacts/bge_vectors.npy` | One 1536-dimensional vector per manifest row, in canonical order. |
| `output/artifacts/simsbt.jsonl` | One SimSBT sequence per manifest row, in canonical order. |
| `output/reports/materialization_summary.json` | Reuse/generation counts and configuration fingerprint. |

The target appears in `manifest_order.jsonl` only to let Step 04 join features with its training split. This script never uses labels while deriving features.
