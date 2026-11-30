# PQVE (P_pre)

Chạy các lệnh trong WSL (Ubuntu 24.04) từ thư mục gốc repo. Mỗi thư mục output phải mới hoặc rỗng.

## Chuẩn bị

```bash
cd /mnt/c/MY-FILES/LAB-THAY-THO/Graduation-Project
python3.11 -m venv ~/venv-lave
source ~/venv-lave/bin/activate
python -m pip install -r PQVE/requirements.txt
```

Cần output Bước 1 và 2 của [LAVE](../LAVE/README.md): `LAVE/output/sup_predictions/` và `LAVE/output/static_metrics/`.

## Bước 1 — Ghép ma trận 34 cột và xác minh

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

- **Input:** `LAVE/output/sup_predictions/`, `LAVE/output/static_metrics/`; `--lave-matrix-dir` (tùy chọn) là `LAVE/output/matrices` của LAVE Bước 4.
- **Output:** `PQVE/output/matrices/{devign,reveal}_{validation,test}_pqve_34.npz`, `manifest.json`, `PQVE/output/verification.json`.

## Bước 2 — Huấn luyện PQVE

```bash
python PQVE/step6_train_pqve.py \
  --matrix-dir PQVE/output/matrices \
  --labels ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet \
  --output PQVE/output/model/pqve_weights.npz
```

- **Input:** `PQVE/output/matrices/*_validation_pqve_34.npz` và `inputs.parquet`.
- **Output:** `PQVE/output/model/pqve_weights.npz`.

## Bước 3 — Chấm điểm test

```bash
python PQVE/step7_evaluate_test.py \
  --weights PQVE/output/model/pqve_weights.npz \
  --matrix-dir PQVE/output/matrices \
  --labels ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet \
  --output-dir PQVE/output/test
```

- **Input:** `pqve_weights.npz`, `PQVE/output/matrices/*_test_pqve_34.npz`, `inputs.parquet`.
- **Output:** `PQVE/output/test/frozen_test_predictions.csv`, `score_lock.json`, `test_metrics.json`.
