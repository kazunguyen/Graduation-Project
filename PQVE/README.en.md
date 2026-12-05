# PQVE (P_pre)

[Tiếng Việt](README.md) | **English**

[Root README](../README.en.md) · [LAVE](../LAVE/README.en.md) · [Evaluation](../evaluating/README.en.md)

Run the commands in WSL (Ubuntu 24.04) from the repository root. Every output folder must be new or empty.

## Preparation

```bash
cd <repo-root>
python3.11 -m venv ~/venv-lave
source ~/venv-lave/bin/activate
python -m pip install -r PQVE/requirements.txt
```

PQVE needs the output of Steps 1 and 2 of [LAVE](../LAVE/README.en.md): `LAVE/output/sup_predictions/` and `LAVE/output/static_metrics/`.

## Step 1 — Build and verify the 34-column matrix

```bash
python PQVE/step4_build_src34_matrix.py \
  --sup-dir LAVE/output/sup_predictions \
  --metrics-dir LAVE/output/static_metrics \
  --output-dir PQVE/output/matrices

python PQVE/verify_pqve_inputs.py \
  --sup-dir LAVE/output/sup_predictions \
  --metrics-dir LAVE/output/static_metrics \
  --matrix-dir PQVE/output/matrices \
  --lave-matrix-dir LAVE/output/matrices \
  --output PQVE/output/verification.json
```

- **Input:** `LAVE/output/sup_predictions/` and `LAVE/output/static_metrics/`. `--lave-matrix-dir` (optional) is the `LAVE/output/matrices` of LAVE Step 4.
- **Output:** `PQVE/output/matrices/{devign,reveal}_{validation,test}_pqve_34.npz`, `manifest.json`, `PQVE/output/verification.json`.

## Step 2 — Train PQVE

```bash
python PQVE/step6_train_pqve.py \
  --matrix-dir PQVE/output/matrices \
  --labels GRACE/output/frozen_inputs/inputs.parquet \
  --output PQVE/output/model/pqve_weights.npz
```

- **Input:** `PQVE/output/matrices/*_validation_pqve_34.npz` and `inputs.parquet`.
- **Output:** `PQVE/output/model/pqve_weights.npz`.

## Step 3 — Score the test split

```bash
python PQVE/step7_evaluate_test.py \
  --weights PQVE/output/model/pqve_weights.npz \
  --matrix-dir PQVE/output/matrices \
  --labels GRACE/output/frozen_inputs/inputs.parquet \
  --output-dir PQVE/output/test
```

- **Input:** `pqve_weights.npz`, `PQVE/output/matrices/*_test_pqve_34.npz`, `inputs.parquet`.
- **Output:** `PQVE/output/test/frozen_test_predictions.csv`, `score_lock.json`, `test_metrics.json`.
