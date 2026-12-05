# Đánh giá trên tập kiểm thử

**Tiếng Việt** | [English](README.en.md)

[README gốc](../README.md) · [LAVE](../LAVE/README.md) · [PQVE](../PQVE/README.md)

Mỗi script so sánh một cặp mô hình A, B trên tập test của Devign và ReVeal, ghi Δ(A, B) = M(A) − M(B) cho AP, AUROC, MCC kèm CI 95%.

```
evaluating/
├── common.py            # phần dùng chung
├── summarize.py         # gộp kết quả thành summary.md cho từng thư mục
├── export_benchmark.py  # gộp mọi phép đánh giá của một cấu hình thành benchmark.json
├── run_all.sh           # chạy tất cả (hoặc chọn thư mục / cấu hình)
├── model_comparison/    # so sánh theo cặp P_post, P_pre, B2, B0 và SUP-LR (9 script)
├── ablation_rq2_rq4/    # LAVE so với các biến thể bỏ thành phần và với PQVE (5 script)
└── results/pen1/{model_comparison,ablation_rq2_rq4}/   # JSON từng phép so sánh, logs/, summary.md
```

## Các file

### `model_comparison/`

| Script | Phép so sánh (A − B) |
|---|---|
| `lave_vs_pqve.py` | LAVE (P_post) − PQVE (P_pre) |
| `lave_vs_b2.py` | LAVE − B2 |
| `lave_vs_b0.py` | LAVE − B0 |
| `pqve_vs_b2.py` | PQVE − B2 |
| `pqve_vs_b0.py` | PQVE − B0 |
| `b2_vs_b0.py` | B2 − B0 |
| `sup_lr_vs_b2.py` | SUP-LR − B2 |
| `lave_vs_sup_lr.py` | LAVE − SUP-LR |
| `sup_lr_vs_b2_by_commit.py` | SUP-LR − B2 trên Devign, tách hàm test có commit đã xuất hiện trong train và chưa xuất hiện (chạy riêng, không nằm trong `run_all.sh`; ReVeal không có `commit_id` nên không kiểm tra được) |

### `ablation_rq2_rq4/`

| Script | Phép so sánh (A − B) |
|---|---|
| `rq2_lave_vs_no_b2_flip.py` | LAVE − LAVE bỏ B2-flip và tín hiệu B2 − B2-flip |
| `rq2_lave_vs_no_b2_nolabel.py` | LAVE − LAVE bỏ B2-nolabel và tín hiệu B2 − B2-nolabel |
| `rq2_lave_vs_no_b2_rand.py` | LAVE − LAVE bỏ trung bình B2-rand |
| `rq3_lave_vs_b2_nocpg.py` | LAVE − LAVE thay B2 bằng B2_nocpg |
| `rq4_lave_vs_pqve.py` | LAVE − PQVE |

## Chạy (WSL, từ thư mục gốc repo)

- **Input:** `LAVE/output/test` (`--step7-dir`) và `LAVE/output/rq23` (`--step8-dir`) từ [LAVE Bước 7, 8](../LAVE/README.md); `PQVE/output/test` (`--pqve-dir`) và `PQVE/output/model/pqve_weights.npz` (`--pqve-weights`) từ [PQVE](../PQVE/README.md); `inputs.parquet`.

```bash
source ~/venv-lave/bin/activate
python evaluating/model_comparison/lave_vs_pqve.py     # một phép so sánh
bash evaluating/run_all.sh pen1                        # tất cả, cấu hình pen1
bash evaluating/run_all.sh model_comparison pen1       # chỉ thư mục model_comparison
bash evaluating/run_all.sh ablation_rq2_rq4 pen1       # chỉ thư mục ablation_rq2_rq4
python evaluating/export_benchmark.py --config pen1    # gộp thành benchmark.json
```

- **Output:** `evaluating/results/pen1/<thư mục>/<tên>.json` (từng phép so sánh), `summary.md`; `evaluating/results/pen1/benchmark.json` (tất cả).
- **Tùy chọn:** `--report-docx FILE.docx` đối chiếu từng giá trị với bảng của file báo cáo.
