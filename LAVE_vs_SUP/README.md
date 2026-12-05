# LAVE_vs_SUP

**Tiếng Việt** | [English](README.en.md)

[README gốc](../README.md) · [Complementarity](../Complementarity/README.md) · [Đánh giá](../evaluating/README.md)

Phân tích phụ về bộ phân loại có giám sát SUP-LR (README gốc, Phần IX). Các script chỉ đọc điểm đã khóa, không huấn luyện lại mô hình. Chạy trong WSL (Ubuntu 24.04) từ thư mục gốc repo, môi trường như [LAVE](../LAVE/README.md), sau Phần II–IV và Phần VIII của README gốc (cần các mốc SUP của [Complementarity](../Complementarity/README.md)).

| Script | Việc |
|---|---|
| `lave_vs_sup.py` | ΔAP, ΔAUROC, ΔMCC của LAVE − SUP-LR và LAVE − SUP-MLP (seed 42, 43, 44), CI 95% bằng bootstrap ghép cặp theo nhóm như `evaluating/common.py` (5.000 lượt, seed 20261117). Kiểm SHA-256 của các tệp dự đoán đã khóa trước khi đọc nhãn test. |
| `why_sup_beats_b2.py` | Chẩn đoán vì sao SUP-LR hơn B2 trên test: AUROC của B2, SUP-LR và hai bộ dự đoán tắt không dùng nhãn (nhãn của donor truy xuất được, tỷ lệ dương của commit trong train), AUROC tách theo commit đã có hay chưa có trong train (chỉ Devign), theo dự án và tương quan hạng giữa hai vector điểm. |
| `embedding_geometry.py` | Hình học của vector CodeT5 đóng băng có sẵn gom các hàm cùng commit của Devign hay không (láng giềng gần nhất theo cosine trong train, không dùng nhãn cho phần hình học). |
| `reveal_source_check.py` | Phân tích tương ứng trên ReVeal theo `source_id`, chính là nhóm (tệp) dùng trong bootstrap. |

## Chạy

```bash
source ~/venv-lave/bin/activate
python LAVE_vs_SUP/lave_vs_sup.py
python LAVE_vs_SUP/why_sup_beats_b2.py
python LAVE_vs_SUP/embedding_geometry.py
python LAVE_vs_SUP/reveal_source_check.py
```

- **Output:** [results/lave_vs_sup.json](results/lave_vs_sup.json), [results/summary.md](results/summary.md) và [results/why_sup_beats_b2.json](results/why_sup_beats_b2.json). Hai script cuối chỉ in kết quả ra màn hình.
- Số liệu SUP-LR − B2 và phần tách theo commit trong Chương 3 của khóa luận lấy từ `evaluating/model_comparison/sup_lr_vs_b2.py` và `sup_lr_vs_b2_by_commit.py`, không từ thư mục này.
