# GRACE Framework Benchmark Results

## Dataset: Devign (C/C++ Vulnerability)

Kết quả thu được từ quá trình chạy trên 2 notebook `setup_and_run_wsl.ipynb` của cả hai phương pháp.

| Phương pháp (Pipeline) | Cấu hình | Accuracy | Precision | Recall | F1-Score |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Code-Based** | Baseline (Chỉ mã nguồn) | 54.70% | 51.55% | 41.23% | 45.81% |
| **Code-Based** | GRACE (Mã nguồn + Graph + Example) | 55.25% | 53.40% | 28.74% | 37.37% |
| **Paper-Based** | Baseline (Chỉ mã nguồn) | 52.54% | 46.82% | 48.40% | 47.60% |
| **Paper-Based** | GRACE (Mã nguồn + Graph + Example) | 54.52% | 48.56% | 36.07% | 41.40% |

> *Ghi chú: Điểm số của Baseline giữa hai phương pháp có sự chênh lệch nhẹ do việc xử lý prompt text (Paper-based bắt buộc LLM chỉ trả về `1` hoặc `0`, trong khi Code-based parse chuỗi `Vulnerable/Non-vulnerable` phức tạp hơn).*

---

## Dataset: Reveal (C/C++ Vulnerability)

Kết quả thu được từ quá trình chạy trên máy Local thông qua WSL.

| Phương pháp (Pipeline) | Cấu hình | Accuracy | Precision | Recall | F1-Score |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Code-Based** | Baseline | 66.14% | 11.97% | 36.96% | 18.09% |
| **Code-Based** | GRACE | 79.33% | 13.68% | 19.57% | 16.10% |
| **Paper-Based** | Baseline | 54.05% | 9.21% | 40.00% | 14.97% |
| **Paper-Based** | GRACE | 67.24% | 11.85% | 34.78% | 17.68% |
| **GRACE Enhanced** | Baseline (basep) | 53.47% | 9.25% | 40.87% | 15.09% |
| **GRACE Enhanced** | GRACE Enhanced (C1+C2+C4) | 62.45% | 12.86% | 46.96% | 20.19% |
| **GRACE Enhanced** | GRACE+GEPA (C1+C2+C3+C4) | 87.35% | 15.48% | 5.68% | 8.31% |
