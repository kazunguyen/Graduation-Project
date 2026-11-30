# Đánh giá trên tập kiểm thử: mỗi file một phép so sánh

Thư mục này chứa các script đánh giá tách riêng theo hai phần của báo cáo (so sánh mô hình và phân tích bổ sung RQ2–RQ4); **mỗi file so sánh đúng một cặp mô hình** trên tập test của Devign và ReVeal,
và báo cáo Δ_M(A, B) = M(A) − M(B) cho AP, AUROC và MCC kèm CI 95%. Quy ước giống báo cáo: bootstrap ghép cặp theo nhóm (commit với Devign, file với ReVeal),
5.000 lượt, seed 20261117; MCC dùng ngưỡng của PQVE đã khóa trên validation cho mọi mô hình.

```
evaluating/
├── common.py            # phần dùng chung: đọc dự đoán đã khóa, bootstrap, đọc bảng trong file Word
├── summarize.py         # gộp kết quả thành summary.md cho từng thư mục
├── export_benchmark.py  # gộp mọi phép đánh giá của một cấu hình thành một file benchmark.json
├── run_all.sh           # chạy tất cả (hoặc chọn thư mục / cấu hình)
├── model_comparison/    # So sánh trên tập kiểm thử: so sánh theo cặp P_post, P_pre, B2, B0 (6 script)
├── ablation_rq2_rq4/    # Phân tích bổ sung RQ2–RQ4: bỏ từng thành phần khỏi LAVE (5 script)
└── results/pen1/{model_comparison,ablation_rq2_rq4}/   # JSON từng phép so sánh, logs/, summary.md
```

## Các file

### So sánh trên tập kiểm thử (`model_comparison/`)

| Script | Phép so sánh (A − B) | Dòng trong bảng so sánh của báo cáo |
|---|---|---|
| `lave_vs_pqve.py` | LAVE (P_post) − PQVE (P_pre) | `P_post − P_pre` |
| `lave_vs_b2.py` | LAVE − B2 | `P_post − B2` |
| `lave_vs_b0.py` | LAVE − B0 | `P_post − B0` |
| `pqve_vs_b2.py` | PQVE − B2 | `P_pre − B2` |
| `pqve_vs_b0.py` | PQVE − B0 | `P_pre − B0` |
| `b2_vs_b0.py` | B2 − B0 | `B2 − B0` |

### Phân tích bổ sung RQ2–RQ4 (`ablation_rq2_rq4/`): bỏ từng thành phần khỏi LAVE

| Script | Phép so sánh (A − B) | Câu hỏi |
|---|---|---|
| `rq2_lave_vs_no_b2_flip.py` | LAVE − LAVE bỏ điểm B2-flip và tín hiệu B2 − B2-flip | RQ2 |
| `rq2_lave_vs_no_b2_nolabel.py` | LAVE − LAVE bỏ điểm B2-nolabel và tín hiệu B2 − B2-nolabel | RQ2 |
| `rq2_lave_vs_no_b2_rand.py` | LAVE − LAVE bỏ điểm trung bình B2-rand | RQ2 |
| `rq3_lave_vs_b2_nocpg.py` | LAVE − LAVE thay B2 bằng B2_nocpg | RQ3 |
| `rq4_lave_vs_pqve.py` | LAVE − PQVE (dòng `P_pre` của bảng phân tích bổ sung) | RQ4 |

`model_comparison/lave_vs_pqve.py` và `ablation_rq2_rq4/rq4_lave_vs_pqve.py` tính cùng một phép so sánh P_post − P_pre; chúng được tách ra để mỗi thư mục có đủ script và mỗi script chỉ đối chiếu với bảng của thư mục mình.

## Đầu vào

Các script không huấn luyện gì; chúng đọc dự đoán test **không nhãn** do LAVE bước 7 (`LAVE/output/test/`: `P_pre`, `P_post`, `B2`, `B0`) và bước 8 (`LAVE/output/rq23/<biến thể>/`: mỗi biến thể RQ2/RQ3 một thư mục) đã khóa. SHA-256 của các file dự đoán được kiểm tra với file khóa (`score_lock.json`) trước khi đọc nhãn test từ `inputs.parquet`.
Cần chạy xong LAVE bước 1–8 ([LAVE/README.md](../LAVE/README.md)). Mặc định script đọc `LAVE/output/test` (`--step7-dir`) và `LAVE/output/rq23` (`--step8-dir`), ghi kết quả vào `results/pen1/`.

## Cách chạy (WSL, từ thư mục gốc repo)

```bash
source ~/venv-lave/bin/activate
python evaluating/model_comparison/lave_vs_pqve.py             # một phép so sánh, cấu hình pen1 -> results/pen1/model_comparison/
python evaluating/ablation_rq2_rq4/rq2_lave_vs_no_b2_flip.py --report-docx /duong/dan/bao_cao.docx   # tuỳ chọn: đối chiếu với file báo cáo
bash evaluating/run_all.sh pen1                        # cả hai thư mục (đặt REPORT_DOCX=/duong/dan/bao_cao.docx để kèm đối chiếu)
bash evaluating/run_all.sh model_comparison pen1               # chỉ thư mục model_comparison
bash evaluating/run_all.sh ablation_rq2_rq4 pen1               # chỉ thư mục ablation_rq2_rq4
```

## Đầu ra

Mỗi script ghi `<output-dir>/<tên>.json` (mặc định `evaluating/results/pen1/<thư mục>/`) gồm AP/AUROC/MCC của A và B, Δ và CI 95%. Với `--report-docx FILE.docx` script còn đối chiếu từng giá trị với bảng tương ứng của file báo cáo, ghi kết quả vào cùng file JSON và trả mã thoát khác 0 nếu có giá trị không khớp. `run_all.sh` ghi thêm `logs/` và `summary.md` cho từng thư mục.

## Xuất file benchmark.json

Sau khi chạy xong các script so sánh, `export_benchmark.py` gộp kết quả của từng phép đánh giá (mỗi script một phần tử) thành một file `results/<cấu hình>/benchmark.json`; `run_all.sh` gọi nó ở cuối mỗi cấu hình. Mỗi phần tử gồm hai mô hình A và B, số mẫu, số nhóm và ngưỡng PQVE của từng dataset, AP/AUROC/MCC của cả hai mô hình, Δ và CI 95%, thiết lập bootstrap, SHA-256 của dự đoán đã khóa và (nếu có `--report-docx`) từng giá trị đã đối chiếu.

```bash
python evaluating/export_benchmark.py                  # mọi cấu hình có trong evaluating/results/
python evaluating/export_benchmark.py --config pen1    # một cấu hình
```
