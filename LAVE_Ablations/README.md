# LAVE_Ablations

**Tiếng Việt** | [English](README.en.md)

[README gốc](../README.md) · [LAVE](../LAVE/README.md) · [Đánh giá](../evaluating/README.md)

Đối chứng LAVE bỏ 102 tích tương tác (mô hình 47 cột). Chạy trong WSL (Ubuntu 24.04) từ thư mục gốc repo, môi trường như [LAVE](../LAVE/README.md). Mỗi thư mục output phải mới hoặc rỗng.

| File | Việc |
|---|---|
| `step1_score_no_interactions.py` | Fit mô hình 47 cột trên validation, chấm điểm test (không đọc nhãn test) |
| `evaluate_lave_vs_no_interactions.py` | Δ(LAVE 149 cột, LAVE 47 cột) |
| `evaluate_no_interactions_vs_pqve.py` | Δ(LAVE 47 cột, PQVE) |
| `export_benchmark.py` | Gộp kết quả thành `benchmark.json` |
| `run_all.sh` | Chạy tất cả cho cấu hình pen1 và/hoặc pen10 |

## Chạy

- **Input:** `LAVE/output/matrices`, `LAVE/output/test` ([LAVE](../LAVE/README.md) Bước 4, 7); `PQVE/output/test` và `PQVE/output/model/pqve_weights.npz` ([PQVE](../PQVE/README.md)); `inputs.parquet`.

```bash
source ~/venv-lave/bin/activate
bash LAVE_Ablations/run_all.sh pen1        # pen10: dùng LAVE/output/test_pen10
```

- **Output:** `LAVE_Ablations/output/<cấu hình>/ABL_no_interaction_products/` (`frozen_predictions.csv`, `score_lock.json`); `LAVE_Ablations/results/<cấu hình>/` (`lave_vs_no_interactions.json`, `no_interactions_vs_pqve.json`, `benchmark.json`).
