# LAVE (P_post)

**Tiếng Việt** | [English](README.en.md)

[README gốc](../README.md) · [PQVE](../PQVE/README.md) · [Đánh giá](../evaluating/README.md)

Chạy các lệnh trong WSL (Ubuntu 24.04) từ thư mục gốc repo. Mỗi thư mục output phải mới hoặc rỗng.

## Chuẩn bị

```bash
cd <repo-root>
python3.11 -m venv ~/venv-lave
source ~/venv-lave/bin/activate
python -m pip install -r LAVE/requirements.txt
```

Dữ liệu cần có (không nằm trong Git; cách tải từ Drive ở [README gốc, Phần II, Mục 0](../README.md#0-chuẩn-bị-dữ-liệu-phần-i-bỏ-qua-nếu-đã-chạy-xong-phần-i-bước-14)):

| Dữ liệu | Vị trí |
|---|---|
| Freeze: raw, manifest từng split, donor bank | `GRACE/output/research_freeze_20261101/` |
| Cache CodeT5 | `GRACE/output/local_full/{devign,reveal}/embedding_cache/{train,validation,test}/` |
| Điểm benchmark các arm | [`GRACE/benchmarking/output/benchmark_results.json`](../GRACE/benchmarking/output/benchmark_results.json) |
| Bảng nhãn và nhóm validation/test (`inputs.parquet`) | `GRACE/output/frozen_inputs/inputs.parquet`, dựng bằng `python GRACE/build_frozen_inputs.py` ([README gốc, Phần I, mục 5.0 B](../README.md#b-chốt-cây-dữ-liệu-local)) |

## Bước 1 — Huấn luyện các view SUP

```bash
python LAVE/step1_train_sup.py \
  --output-root LAVE/output/sup_predictions
```

- **Input:** freeze và cache CodeT5 ở bảng trên.
- **Output:** `LAVE/input/sup_inputs/` (lock, NPZ CodeT5) và `LAVE/output/sup_predictions/{devign,reveal}/sup_{validation,test}.npz` (8 cột SUP/gate).
- **Tùy chọn:** `--prepare-only` chỉ tạo `LAVE/input/sup_inputs/`; `--export-xpre <thư mục>` lưu đầu ra H3-B sau khi fit; `--locked-xpre [thư mục]` sao chép 8 cột từ đầu ra H3-B đã lưu (mặc định `LAVE/locked_h3b/donor_bank_fit`) thay vì fit.

## Bước 2 — Tính 26 đặc trưng mã tĩnh

```bash
python LAVE/step2_compute_source_metrics.py \
  --output-dir LAVE/output/static_metrics
```

- **Input:** `LAVE/input/sup_inputs/` từ Bước 1.
- **Output:** `LAVE/output/static_metrics/{devign,reveal}_{validation,test}_static_metrics.csv`.

## Bước 3 — Tạo 10 điểm LLM

```bash
python LAVE/step3_aggregate_llm_scores.py \
  --benchmark-results GRACE/benchmarking/output/benchmark_results.json \
  --output-dir LAVE/output/llm_10
```

- **Input:** `GRACE/benchmarking/output/benchmark_results.json`.
- **Output:** `LAVE/output/llm_10/*_llm_10.csv`, `manifest.json`.

## Bước 4 — Tạo ma trận 149 cột

```bash
python LAVE/step4_build_interaction_matrix.py \
  --sup-dir LAVE/output/sup_predictions \
  --metrics-dir LAVE/output/static_metrics \
  --llm-dir LAVE/output/llm_10 \
  --output-dir LAVE/output/matrices
```

- **Input:** output của Bước 1, 2, 3.
- **Output:** `LAVE/output/matrices/{devign,reveal}_{validation,test}_lave_raw47.npz` và `_lave_149.npz`, `{devign,reveal}_validation_scalers.json`, `manifest.json`.

## Bước 5 — Xác minh đầu vào

```bash
python LAVE/verify_lave_inputs.py \
  --sup-dir LAVE/output/sup_predictions \
  --metrics-dir LAVE/output/static_metrics \
  --llm-dir LAVE/output/llm_10 \
  --benchmark-results GRACE/benchmarking/output/benchmark_results.json \
  --matrix-dir LAVE/output/matrices \
  --output LAVE/output/verification.json
```

- **Input:** output của Bước 1–4 và `GRACE/benchmarking/output/benchmark_results.json`.
- **Output:** `LAVE/output/verification.json`.

## Bước 6 — Huấn luyện LAVE

```bash
python LAVE/step6_train_lave.py \
  --matrix-dir LAVE/output/matrices \
  --labels GRACE/output/frozen_inputs/inputs.parquet \
  --output LAVE/output/model/lave_weights.npz
```

- **Input:** `LAVE/output/matrices/*_validation_lave_raw47.npz` và `inputs.parquet`.
- **Output:** `LAVE/output/model/lave_weights.npz` (kèm ngưỡng MCC theo OOF của mô hình), `lave_weights.json`.
- **Tùy chọn:** `--interaction-penalty` (mặc định 1,0).

## Bước 7 — Chấm điểm test

```bash
python LAVE/step7_score_test.py \
  --weights LAVE/output/model/lave_weights.npz \
  --matrix-dir LAVE/output/matrices \
  --benchmark-results GRACE/benchmarking/output/benchmark_results.json \
  --output-dir LAVE/output/test
```

- **Input:** `lave_weights.npz`, ma trận test của Bước 4, `GRACE/benchmarking/output/benchmark_results.json`.
- **Output:** `LAVE/output/test/frozen_test_predictions.csv` (P_post, B2, B0), `score_lock.json`.

## Bước 8 — Chấm điểm các biến thể RQ2/RQ3

| Script | Biến thể |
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

- **Input:** ma trận của Bước 4, `inputs.parquet`, `LAVE/output/test` của Bước 7; riêng `RQ3_B2_replaced_by_B2_nocpg` cần thêm `GRACE/B2s/B2-nocpg/`.
- **Output:** `LAVE/output/rq23/<biến thể>/frozen_predictions.csv`, `score_lock.json`.

## Tính chỉ số

AP/AUROC/MCC và Δ của Bước 7, 8 do [`evaluating/`](../evaluating/README.md) tính, sau khi đã chạy [PQVE](../PQVE/README.md).
