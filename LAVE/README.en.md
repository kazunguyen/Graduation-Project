# LAVE (P_post)

[Tiếng Việt](README.md) | **English**

[Root README](../README.en.md) · [PQVE](../PQVE/README.en.md) · [Evaluation](../evaluating/README.en.md)

Run the commands in WSL (Ubuntu 24.04) from the repository root. Every output folder must be new or empty.

## Preparation

```bash
cd <repo-root>
python3.11 -m venv ~/venv-lave
source ~/venv-lave/bin/activate
python -m pip install -r LAVE/requirements.txt
```

Required data (not in Git, the Drive download is described in the [root README, Part II, Section 0](../README.en.md#0-prepare-the-part-i-data-skip-if-part-i-steps-14-are-done)):

| Data | Location |
|---|---|
| Freeze: raw splits, per-split manifests, donor bank | `GRACE/output/research_freeze_20261101/` |
| CodeT5 cache | `GRACE/output/local_full/{devign,reveal}/embedding_cache/{train,validation,test}/` |
| Benchmark scores of the arms | [`GRACE/benchmarking/output/benchmark_results.json`](../GRACE/benchmarking/output/benchmark_results.json) |
| Validation/test labels and groups (`inputs.parquet`) | `GRACE/output/frozen_inputs/inputs.parquet`, built with `python GRACE/build_frozen_inputs.py` ([root README, Part I, item 5.0 B](../README.en.md#b-fix-the-local-data-tree)) |

## Step 1 — Train the SUP views

```bash
python LAVE/step1_train_sup.py \
  --output-root LAVE/output/sup_predictions
```

- **Input:** the freeze and the CodeT5 cache of the table above.
- **Output:** `LAVE/input/sup_inputs/` (lock, CodeT5 NPZ) and `LAVE/output/sup_predictions/{devign,reveal}/sup_{validation,test}.npz` (8 SUP/gate columns).
- **Options:** `--prepare-only` only creates `LAVE/input/sup_inputs/`. `--export-xpre <folder>` saves the H3-B output after fitting. `--locked-xpre [folder]` copies the 8 columns from a saved H3-B output (default `LAVE/locked_h3b/donor_bank_fit`) instead of fitting.

## Step 2 — Compute the 26 static code features

```bash
python LAVE/step2_compute_source_metrics.py \
  --output-dir LAVE/output/static_metrics
```

- **Input:** `LAVE/input/sup_inputs/` from Step 1.
- **Output:** `LAVE/output/static_metrics/{devign,reveal}_{validation,test}_static_metrics.csv`.

## Step 3 — Build the 10 LLM scores

```bash
python LAVE/step3_aggregate_llm_scores.py \
  --benchmark-results GRACE/benchmarking/output/benchmark_results.json \
  --output-dir LAVE/output/llm_10
```

- **Input:** `GRACE/benchmarking/output/benchmark_results.json`.
- **Output:** `LAVE/output/llm_10/*_llm_10.csv`, `manifest.json`.

## Step 4 — Build the 149-column matrix

```bash
python LAVE/step4_build_interaction_matrix.py \
  --sup-dir LAVE/output/sup_predictions \
  --metrics-dir LAVE/output/static_metrics \
  --llm-dir LAVE/output/llm_10 \
  --output-dir LAVE/output/matrices
```

- **Input:** the output of Steps 1, 2 and 3.
- **Output:** `LAVE/output/matrices/{devign,reveal}_{validation,test}_lave_raw47.npz` and `_lave_149.npz`, `{devign,reveal}_validation_scalers.json`, `manifest.json`.

## Step 5 — Verify the inputs

```bash
python LAVE/verify_lave_inputs.py \
  --sup-dir LAVE/output/sup_predictions \
  --metrics-dir LAVE/output/static_metrics \
  --llm-dir LAVE/output/llm_10 \
  --benchmark-results GRACE/benchmarking/output/benchmark_results.json \
  --matrix-dir LAVE/output/matrices \
  --output LAVE/output/verification.json
```

- **Input:** the output of Steps 1–4 and `GRACE/benchmarking/output/benchmark_results.json`.
- **Output:** `LAVE/output/verification.json`.

## Step 6 — Train LAVE

```bash
python LAVE/step6_train_lave.py \
  --matrix-dir LAVE/output/matrices \
  --labels GRACE/output/frozen_inputs/inputs.parquet \
  --output LAVE/output/model/lave_weights.npz
```

- **Input:** `LAVE/output/matrices/*_validation_lave_raw47.npz` and `inputs.parquet`.
- **Output:** `LAVE/output/model/lave_weights.npz` (with the MCC threshold from the model's OOF predictions) and `lave_weights.json`.
- **Option:** `--interaction-penalty` (default 1.0).

## Step 7 — Score the test split

```bash
python LAVE/step7_score_test.py \
  --weights LAVE/output/model/lave_weights.npz \
  --matrix-dir LAVE/output/matrices \
  --benchmark-results GRACE/benchmarking/output/benchmark_results.json \
  --output-dir LAVE/output/test
```

- **Input:** `lave_weights.npz`, the test matrices of Step 4, `GRACE/benchmarking/output/benchmark_results.json`.
- **Output:** `LAVE/output/test/frozen_test_predictions.csv` (P_post, B2, B0) and `score_lock.json`.

## Step 8 — Score the RQ2/RQ3 variants

| Script | Variant |
|---|---|
| `step8_rq2_no_b2_flip_cue.py` | `RQ2_no_B2_flip_cue` |
| `step8_rq2_no_b2_nolabel_cue.py` | `RQ2_no_B2_nolabel_cue` |
| `step8_rq2_no_b2_rand_mean.py` | `RQ2_no_B2_rand_mean` |
| `step8_rq3_b2_replaced_by_nocpg.py` | `RQ3_B2_replaced_by_B2_nocpg` |

```bash
for v in rq2_no_b2_flip_cue:RQ2_no_B2_flip_cue rq2_no_b2_nolabel_cue:RQ2_no_B2_nolabel_cue \
         rq2_no_b2_rand_mean:RQ2_no_B2_rand_mean rq3_b2_replaced_by_nocpg:RQ3_B2_replaced_by_B2_nocpg; do
  python LAVE/step8_${v%%:*}.py \
    --matrix-dir LAVE/output/matrices \
    --labels GRACE/output/frozen_inputs/inputs.parquet \
    --step7-dir LAVE/output/test \
    --output-dir LAVE/output/rq23/${v##*:}
done
```

- **Input:** the matrices of Step 4, `inputs.parquet`, and `LAVE/output/test` of Step 7. `RQ3_B2_replaced_by_B2_nocpg` also needs `GRACE/B2s/B2-nocpg/`.
- **Output:** `LAVE/output/rq23/<variant>/frozen_predictions.csv` and `score_lock.json`.

## Metrics

AP/AUROC/MCC and the deltas of Steps 7 and 8 are computed by [`evaluating/`](../evaluating/README.en.md), after [PQVE](../PQVE/README.en.md) has been run.
