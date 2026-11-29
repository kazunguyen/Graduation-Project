# GRACE history và benchmark các arm

Ngày: 2026-11-29

## Raw records

Đóng gói 72 `records.jsonl` được chọn vào [`GRACE/history/`](../GRACE/history/) theo cấu trúc `history/{dataset}/{split}/{arm}/{seed}/records.jsonl`. Các file validation giữ nguyên byte; bản test dùng cho public bỏ trường top-level `label`. Trước khi redaction, cả 72 file nguồn đã được đối chiếu SHA-256.

Nguồn chọn run là `GRACE-summary/Runs-management/RUNS.md` cùng manifest. Với các run B3 bị ngắt, dùng B3 test I-28, B3-nodiff I-27, B3-swap I-30 (`resume_latest`) và B3-flip I-31; không chọn checkpoint B3-swap I-29. B1-shuf và B2-rand giữ seed 42/43/44. Bảng từng file và nguồn GitHub nằm trong [GRACE README](../GRACE/README.md#raw-inference-records-cho-ext20); link test trỏ tới bản đã bỏ nhãn.

Bản đầy đủ có nhãn test được giữ trong nguồn local riêng, không push. Bản public trong history không chứa target label của test.

## Notebook benchmark

Notebook [benchmark_grace_arms.ipynb](../GRACE/benchmarking/benchmark_grace_arms.ipynb) có 14 cell arm; loại B1-H2 khỏi tập benchmark. Notebook dùng [thresholds.json](../GRACE/benchmarking/thresholds.json), trong đó B2-flip/B2-rep kế thừa threshold B2. B3-family không có lock riêng thì lấy threshold từ validation và ghi provenance.

Notebook kiểm tra ID coverage, consistency của nhãn frozen và hash input. Nhãn frozen `inputs.parquet` được giữ local, không push. Các metric aggregate được tính từ nhãn đầy đủ trước khi bỏ nhãn theo ID trong test output.

## Kết quả benchmark

Đã chạy đủ 14 arm/68 nhóm. JSON [benchmark_results.json](../GRACE/output/ext20_benchmark/benchmark_results.json) dùng schema v3, khoảng 35.8 MB, gồm metric tổng hợp và điểm theo ID; per-ID test labels đã được loại bỏ. Hash của threshold registry và hash records đầu vào được ghi trong JSON. AP, AUROC, MCC, balanced accuracy, precision, recall, F1, Brier, NLL và confusion counts được tính; notebook không tính bootstrap CI, McNemar hoặc Holm.

Các file đầy đủ và nhãn test vẫn được giữ local. Chỉ push bản redacted ở `main`; không push nhánh/nguồn private giữ bản có nhãn.
