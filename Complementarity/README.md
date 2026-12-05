# Complementarity

**Tiếng Việt** | [English](README.en.md)

[README gốc](../README.md) · [LAVE](../LAVE/README.md) · [PQVE](../PQVE/README.md)

Mốc có giám sát và giá trị bổ sung của LLM: SUP-LR, SUP-MLP, SUP-METRIC (3 seed) so với B2; PQVE và PQVE-B2; bảng sửa–hỏng và routing theo ngân sách gọi LLM; chi phí. Chạy trong WSL (Ubuntu 24.04) từ thư mục gốc repo, môi trường như [LAVE](../LAVE/README.md). Mỗi thư mục output phải mới hoặc rỗng.

| File | Việc |
|---|---|
| `step1_train_anchors.py` | Huấn luyện SUP-LR, SUP-MLP, SUP-METRIC trên donor bank, chọn ngưỡng trên validation, chấm điểm test (không đọc nhãn test) |
| `step2_fit_pqve_b2.py` | Fit PQVE (34 cột SRC-34) và PQVE-B2 (34 cột + 4 cột từ điểm B2) bằng công thức của PQVE, chấm điểm test |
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
  - `Complementarity/output/pqve_b2/`: `pqve_b2_scores.csv`, `pqve_b2_summary.json`, `score_lock.json`.
  - `Complementarity/results/`: `anchors_vs_b2.json`, `pqve_b2.json`, `repair_harm.json`, `routing.json`, `cost.json`, `summary.md`.

### Tính lại các bảng từ điểm đã lưu

Điểm của bước 1 và 2 đã nằm trong `Complementarity/output/` nên chỉ cần chạy lại phần đánh giá (không cần cache CodeT5, không huấn luyện lại; khoảng 20 phút). Cần `inputs.parquet` (nhãn test), `PQVE/output/matrices`, `GRACE/benchmarking/` và `Complementarity/output/`:

```bash
python Complementarity/step3_evaluate.py --output-dir Complementarity/results_rerun
python Complementarity/summarize.py --results-dir Complementarity/results_rerun
```

## Kết quả

- **File:** [results/summary.md](results/summary.md) (đầy đủ: ba bộ phân loại nền, ba ngân sách, chi phí) và các JSON cùng thư mục.
- **Test split;** mỗi mô hình ở ngưỡng riêng (cực đại MCC trên validation hoặc OOF validation), B2 ở ngưỡng khóa trong `thresholds.json`. Δ = M(A) − M(B), CI 95% bootstrap ghép cặp theo nhóm (5.000 lượt, seed 20261117).

Mốc có giám sát so với B2 (seed 42):

| Dataset | So sánh (A − B) | AUROC(A) | MCC(A) | ΔAUROC [CI 95%] | ΔMCC [CI 95%] |
|---|---|---|---|---|---|
| devign | SUP-LR − B2 | 0,6563 | 0,2022 | +0,1258 [+0,0867; +0,1672] | +0,1425 [+0,0787; +0,2102] |
| devign | SUP-MLP − B2 | 0,6618 | 0,2314 | +0,1313 [+0,0927; +0,1725] | +0,1717 [+0,1098; +0,2326] |
| devign | SUP-METRIC − B2 | 0,5670 | 0,1285 | +0,0365 [+0,0041; +0,0693] | +0,0688 [+0,0135; +0,1256] |
| reveal | SUP-LR − B2 | 0,7433 | 0,2396 | +0,1771 [+0,1220; +0,2317] | +0,1752 [+0,1077; +0,2414] |
| reveal | SUP-MLP − B2 | 0,7679 | 0,2896 | +0,2017 [+0,1457; +0,2572] | +0,2251 [+0,1452; +0,3022] |
| reveal | SUP-METRIC − B2 | 0,6726 | 0,1597 | +0,1065 [+0,0555; +0,1557] | +0,0953 [+0,0301; +0,1603] |

H5.1:

| Dataset | ΔMCC(SUP-LR − B2) | AUROC(SUP-LR) | ΔMCC ≥ 0,15 và CI trên 0 | AUROC ≥ 0,68 |
|---|---|---|---|---|
| devign | +0,1425 | 0,6563 | không đạt | không đạt |
| reveal | +0,1752 | 0,7433 | đạt | đạt |

PQVE-B2 − PQVE:

| Dataset | MCC(PQVE) | MCC(PQVE-B2) | ΔAUROC [CI 95%] | ΔMCC [CI 95%] | Kết luận (δ = 0,02) | H5.2 | ΔMCC ở ngưỡng chung của PQVE |
|---|---|---|---|---|---|---|---|
| devign | 0,2813 | 0,2837 | +0,0011 [−0,0003; +0,0025] | +0,0025 [−0,0110; +0,0168] | loại trừ lợi ích ≥ δ | đạt | +0,0135 [+0,0013; +0,0255] |
| reveal | 0,3368 | 0,3371 | −0,0008 [−0,0049; +0,0032] | +0,0003 [−0,0164; +0,0151] | loại trừ lợi ích ≥ δ | đạt | +0,0013 [−0,0105; +0,0112] |

Sửa–hỏng và routing ở ngân sách 10% (bộ phân loại nền SUP-GATE là cột `p_gate`, cột 6 của SRC-34; expert là B2 ở ngưỡng khóa):

| Dataset | B2 sửa / hỏng | Expert ngẫu nhiên sửa | ΔBA(benefit − random) | ΔBA(benefit − confidence) | ΔMCC(benefit − confidence) | Tiêu chí H5.3 đạt |
|---|---|---|---|---|---|---|
| devign | 453 / 810 | 486,3 (q95 508,4) | +0,0187 [+0,0102; +0,0270] | +0,0080 [−0,0022; +0,0184] | +0,0163 [−0,0043; +0,0370] | 2/4 |
| reveal | 121 / 1011 | 150,9 (q95 162,5) | −0,0292 [−0,0522; −0,0085] | −0,0471 [−0,0792; −0,0178] | −0,0410 [−0,0911; +0,0075] | 4/4 |

Chi phí cho 1.000 mẫu test: B2 6.875 giây GPU (Devign) và 6.103 giây GPU (ReVeal); SUP-LR, SUP-MLP, SUP-METRIC dự đoán trong tối đa 0,30 CPU-giây (chưa tính tạo embedding CodeT5 và 26 chỉ số mã tĩnh); huấn luyện 9–329 CPU-giây. Chi tiết trong `results/summary.md`.
