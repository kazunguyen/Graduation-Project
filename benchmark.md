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

(Đang được chạy trên máy Local thông qua WSL, sẽ cập nhật khi hoàn tất)

| Phương pháp (Pipeline) | Cấu hình | Accuracy | Precision | Recall | F1-Score |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Code-Based** | Baseline | TBA | TBA | TBA | TBA |
| **Code-Based** | GRACE | TBA | TBA | TBA | TBA |
| **Paper-Based** | Baseline | TBA | TBA | TBA | TBA |
| **Paper-Based** | GRACE | TBA | TBA | TBA | TBA |
