# Xác minh triển khai — 2026-10-13

Đã thực hiện:

- `python test_reproduction.py -v`: **10 tests passed**. Kiểm tra AST child ORDER/preorder, graph caps và tính toàn vẹn cạnh, khác biệt hai công thức distance, chống query leakage trong candidate cache, cùng top-50 giữa hai profile, semantic reranking nằm trong pool, test subset gate, Unicode context bound và syntax của sáu notebook.
- Audit full frozen Devign test: 2.732 target, full train 21.854; SHA-256 parquet và canonical ID/code đều qua. 2.732 source file cạnh CPG binary khớp code hash, tương ứng 2.731 unique code.
- Audit full frozen ReVeal test: 2.274 target, full train 18.187; SHA-256 parquet và canonical ID/code đều qua. 2.274 source file cạnh CPG binary khớp code hash, tương ứng 2.272 unique code.
- Có 4 unique code hash Devign và 56 unique code hash ReVeal xuất hiện ở cả train/test. Engine loại code trùng query khi retrieval, giữ nguyên toàn bộ target cohort.
- Cả hai profile có bản audit cho cả hai dataset trong `{devign,reveal}/test/reuse_audit.json`.
- Audit ReVeal validation smoke: hai target, giữ full train 18.187, adapter canonical chạy được.
- Joern 4.0.623 hiện có trong WSL đã xuất whole GraphML từ **một** Devign test CPG binary cũ. Graph toàn export có 681 node/5.230 edge; sau lọc ownership của function source có 415 node/3.843 edge, gồm AST/CFG/CDG/REACHING_DEF và các cạnh liên quan. SimSBT có 415 type preorder. Source của binary đã xác minh code hash. Feature này được cache, không parse lại source.
- CodeT5 thật đã load checkpoint local bằng T5 encoder, không dùng Roberta random-weight fallback. Smoke kỹ thuật hai train record + một target trả `(3, 768)` trên CPU. Đã sửa tương thích tokenizer với Transformers hiện có. Đây là kiểm tra encoder, **không** phải run với ngân hàng train bị rút gọn để báo benchmark.
- Candidate smoke: một query Devign và một query ReVeal. Devign dùng Full initial top-50; ReVeal tái dựng ranked samples từ từng canonical train row và đối chiếu được toàn bộ 50 legacy IDs. Chưa xác nhận full cohort candidate equivalence bằng một smoke này; `prepare` kiểm tra từng query trước khi dùng.
- Audit trước sửa contract cho thấy Full vượt cap 25/25 cũ. Ngày 2026-10-13, theo yêu cầu người dùng, revision mới nâng trần chung lên 40/80. Kiểm tra 16 arm hiện có đều trong trần mới, kể cả No-C6 40/60 và No-C5 bỏ graph. Audit reproduction được cập nhật theo revision mới; kết quả experiment và hash lịch sử giữ nguyên.

Chưa thực hiện:

- Chưa encode toàn bộ full train/query cohort và chưa xuất AST/CPG cho toàn bộ demonstrations được chọn. Các stage này được triển khai trong `prepare`, có cache theo data/model/method và dùng lại train embedding giữa validation/test.
- Chưa chạy preparation end-to-end trên full cohort và chưa tạo full baseline predictions/metrics.
- Chưa gọi Vertex inference API trong đợt triển khai này.

Không dùng audit/smoke để khẳng định detection tốt hơn hoặc tuyên bố toàn bộ pipeline đã tái lập chính xác tác giả. Run đầy đủ cần review/freeze các thích nghi, chạy prepare rồi infer. Không còn yêu cầu chạy lại Full chỉ vì cap 25/25 cũ; vẫn cần xác nhận các điều kiện so sánh khác và ghi rõ renderer No-C6 lịch sử có cap edge thấp hơn.

## 2026-10-13: sửa lỗi RAM notebook Devign

Traceback lưu trong notebook: `pipeline.audit -> graph_sources -> file_hash(target.c)`, `OSError: [Errno 12] Cannot allocate memory`. Tại thời điểm đó batch nền vẫn encode CodeT5; notebook giữ graph index với payload node/edge đầy đủ trong RAM. Đã dừng batch có chủ đích (KeyboardInterrupt) để nhường máy cho notebook.

Đã sửa: đọc graph index và retrieval cũ từng dòng, chỉ giữ provenance/candidate IDs cần thiết; đọc cột code parquet theo batch; hash dùng lại buffer 64 KiB; mặc định CodeT5 batch 4 và một worker Joern; embedding ghi qua memmap, cache đọc mmap; giải phóng decoder/encoder giữa các stage; graph LRU tối đa hai mẫu; JVM Joern heap tối đa 2 GB; khóa shared cache chặn hai pipeline chạy đồng thời. Các notebook giữ nguyên lựa chọn dataset/split và cờ chạy của người dùng.

Chạy thực tế lại `audit --dataset devign --split test --workers 1` hoàn tất: 21.854 train, 2.732 test, 2.732 source CPG khớp, không có rejection; cohort/prompt identity và cap 40/80 vẫn hợp lệ. Python engine/template/batch và code cell của sáu notebook compile được. Không chạy test suite, không chạy lại full preparation/inference sau sửa RAM. Người dùng cần Restart Kernel rồi Run All để nạp engine mới và giải phóng traceback/đối tượng còn giữ từ lần lỗi.

## 2026-10-13: sửa regression source_cpg null

Bản đọc graph index tiết kiệm RAM thêm khóa `source_cpg` với giá trị None khi JSON không chứa trường này. `row.get("source_cpg", "")` không thay None bằng chuỗi mặc định nên gây AttributeError tại local_path. Đã chặn null/chuỗi rỗng/kiểu không hợp lệ trước khi resolve đường dẫn, ghi rejection `missing_or_invalid_source_cpg` và giữ nguyên target; preparation tạo CPG từ source đã xác minh thay vì dùng graph thiếu provenance. local_path cũng kiểm tra đầu vào rõ ràng. Các notebook nạp lại module engine khi chạy cell cấu hình để không tiếp tục dùng class đã import từ bản cũ.

Audit Devign validation chạy thực tế hoàn tất trên 21.854 train và 2.604 target: cả 2.604 graph index thiếu source_cpg đều được ghi nhận, không còn AttributeError. Không có inference mới trong lần sửa này.
