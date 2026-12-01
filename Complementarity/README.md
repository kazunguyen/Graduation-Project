# Complementarity

Mốc có giám sát và giá trị bổ sung của LLM: SUP-LR, SUP-MLP, SUP-METRIC (3 seed) so với B2; cặp P_pre / P_post(B2); bảng sửa–hỏng và routing theo ngân sách gọi LLM; chi phí. Chạy trong WSL (Ubuntu 24.04) từ thư mục gốc repo, môi trường như [LAVE](../LAVE/README.md). Mỗi thư mục output phải mới hoặc rỗng.

| File | Việc |
|---|---|
| `step1_train_anchors.py` | Huấn luyện SUP-LR, SUP-MLP, SUP-METRIC trên donor bank, chọn ngưỡng trên validation, chấm điểm test (không đọc nhãn test) |
| `step2_fit_pre_post.py` | Fit P_pre (34 cột SRC-34) và P_post(B2) (34 cột + 4 cột từ điểm B2) bằng công thức của PQVE, chấm điểm test |
| `step3_evaluate.py` | H5.1, H5.2, bảng sửa–hỏng (expert hằng và ngẫu nhiên), routing 5/10/25% (H5.3), chi phí; đọc nhãn test sau khi kiểm SHA-256 của hai lock |
| `summarize.py` | Gộp kết quả thành `results/summary.md` |
| `run_all.sh` | Chạy cả bốn bước |

## Chạy

- **Input:**
  - `LAVE/input/sup_inputs/` ([LAVE](../LAVE/README.md) Bước 1, `--prepare-only` đủ) và freeze `GRACE/output/research_freeze_20261101/`.
  - `PQVE/output/matrices`, `PQVE/output/test`, `PQVE/output/model/pqve_weights.npz` ([PQVE](../PQVE/README.md)).
  - `GRACE/benchmarking/output/benchmark_results.json`, `GRACE/benchmarking/thresholds.json`, `GRACE/history/` (thời gian chạy B2) và `inputs.parquet`.

```bash
source ~/venv-lave/bin/activate
bash Complementarity/run_all.sh
```

Chạy đủ mất khoảng 50 phút (SUP-MLP khoảng 25 phút, `step3_evaluate.py` khoảng 20 phút).

- **Output:**
  - `Complementarity/output/anchors/`: `anchor_scores.csv`, `anchor_summary.json`, `score_lock.json`.
  - `Complementarity/output/pre_post/`: `pre_post_scores.csv`, `pre_post_summary.json`, `score_lock.json`.
  - `Complementarity/results/`: `anchors_vs_b2.json`, `pre_post.json`, `repair_harm.json`, `routing.json`, `cost.json`, `summary.md`.

## Kết quả

- **File:** [results/summary.md](results/summary.md) (đầy đủ: ba bộ phân loại nền, ba ngân sách, chi phí) và các JSON cùng thư mục.
- **Test split;** mỗi mô hình ở ngưỡng riêng (cực đại MCC trên validation hoặc OOF validation), B2 ở ngưỡng khóa trong `thresholds.json`. Δ = M(A) − M(B), CI 95% bootstrap ghép cặp theo nhóm (5.000 lượt, seed 20261117).

Mốc có giám sát so với B2 (seed 42):

| Dataset | So sánh (A − B) | AUROC(A) | MCC(A) | ΔAUROC [CI 95%] | ΔMCC [CI 95%] |
|---|---|---|---|---|---|
| devign | SUP-LR − B2 | 0,6564 | 0,2145 | +0,1259 [+0,0869; +0,1672] | +0,1547 [+0,0896; +0,2220] |
| devign | SUP-MLP − B2 | 0,6621 | 0,2060 | +0,1316 [+0,0923; +0,1739] | +0,1463 [+0,0839; +0,2104] |
| devign | SUP-METRIC − B2 | 0,5670 | 0,1285 | +0,0365 [+0,0041; +0,0693] | +0,0688 [+0,0135; +0,1256] |
| reveal | SUP-LR − B2 | 0,7433 | 0,2415 | +0,1771 [+0,1219; +0,2316] | +0,1771 [+0,1095; +0,2434] |
| reveal | SUP-MLP − B2 | 0,7649 | 0,2688 | +0,1987 [+0,1466; +0,2489] | +0,2043 [+0,1379; +0,2709] |
| reveal | SUP-METRIC − B2 | 0,6726 | 0,1597 | +0,1065 [+0,0555; +0,1557] | +0,0953 [+0,0301; +0,1603] |

H5.1:

| Dataset | ΔMCC(SUP-LR − B2) | AUROC(SUP-LR) | ΔMCC ≥ 0,15 và CI trên 0 | AUROC ≥ 0,68 |
|---|---|---|---|---|
| devign | +0,1547 | 0,6564 | đạt | không đạt |
| reveal | +0,1771 | 0,7433 | đạt | đạt |

P_post(B2) − P_pre:

| Dataset | MCC(P_pre) | MCC(P_post) | ΔAUROC [CI 95%] | ΔMCC [CI 95%] | Kết luận (δ = 0,02) | H5.2 |
|---|---|---|---|---|---|---|
| devign | 0,2813 | 0,2837 | +0,0011 [−0,0003; +0,0025] | +0,0025 [−0,0110; +0,0168] | loại trừ lợi ích ≥ δ | đạt |
| reveal | 0,3368 | 0,3371 | −0,0008 [−0,0049; +0,0032] | +0,0003 [−0,0164; +0,0151] | loại trừ lợi ích ≥ δ | đạt |

Sửa–hỏng (bộ phân loại H3B_GATE, expert B2) và routing:

| Dataset | B2 sửa | B2 làm hỏng | Expert ngẫu nhiên sửa | ΔBA(benefit − random), q = 10% | Cận trên CI < 0,01 | Sửa ≤ q95 ngẫu nhiên |
|---|---|---|---|---|---|---|
| devign | 453 | 810 | 486,3 (q95 508,4) | +0,0187 [+0,0102; +0,0270] | không đạt | đạt |
| reveal | 121 | 1011 | 150,9 (q95 162,5) | −0,0292 [−0,0522; −0,0085] | đạt | đạt |

Chi phí cho 1.000 mẫu test: B2 6.875 giây GPU (Devign) và 6.103 giây GPU (ReVeal); SUP-LR, SUP-MLP, SUP-METRIC dự đoán trong dưới 0,4 CPU-giây (chưa tính tạo embedding CodeT5 và 26 chỉ số mã tĩnh); huấn luyện 8–430 CPU-giây. Chi tiết trong `results/summary.md`.
