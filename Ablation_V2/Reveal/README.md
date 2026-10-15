# Reveal — Ablation V2 trên nền code-based

Các notebook trong Ablations/ hiện dùng runner code-based v2. Định nghĩa các arm, cache và cách chạy nằm trong [Ablations/README.md](Ablations/README.md).

- Cohort test cố định: 2.274 mẫu; snapshot ID/code và sealed label được ghim trong Contract/.
- Full, 7 No-C, Grace-baseline và 7 Plus-C dùng CodeT5/whitening/semantic shortlist từ Reproduced-Code-Based.
- Cache nặng đã có được đọc tại chỗ; cache mới trong Ablations/_v2/, output từng arm trong test_v2/. Các thư mục test/ cũ được giữ.
- C6 dùng PDG có ánh xạ node–cạnh đã xuất trước đó; manifest ghi rõ thay đổi nguồn biểu diễn so với graph legacy baseline.

Runner Reveal đã nối cùng implementation. Cần baseline Reproduced-Code-Based/reveal/full-pipeline.ipynb hoàn tất prepare/freeze trước khi chạy các arm; runner sẽ báo chờ nếu cache chưa sẵn sàng, không tự encode lại.

Kết quả trong [ket-qua-so-sanh.md](../ket-qua-so-sanh.md) và test/ thuộc implementation cũ dùng Jaccard, không phải kết quả code-based v2. Chưa gọi inference v2 trong lần triển khai này. Test cohort đã được đánh giá ở các phiên bản trước; các lần chạy tiếp theo là đánh giá lại cùng cohort.

Chi tiết kiểm tra: [VALIDATION_V2.md](../Devign/Ablations/VALIDATION_V2.md).
