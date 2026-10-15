# Kiểm tra code-based ablation v2 — 2026-10-15

## Đã kiểm tra

- 12 regression checks: control các arm, demo budget native, class shortfall trong semantic shortlist, MMR, C6 độc lập C5, cap graph, graph unavailable, freeze drift trước API, completion cũ, checkpoint ranking bị cắt cuối/duplicate, readiness Reveal và compile cả 32 notebook.
- Bitset LCS cho syntax cho kết quả bằng edit-distance native (insert/delete=1, substitute=2) trên 961 cặp sequence, gồm sequence rỗng/lặp. Giúp tránh fallback Python quadratic khi runtime thiếu RapidFuzz; không đổi điểm similarity.
- Cache thật Devign: kiểm tra 21.854 vector train, 2.732 vector test, index ID/code từng vector, checksum projection và semantic top-5 của toàn bộ 2.732 target.
- Replay 142 prompt baseline, gồm toàn bộ 120 target graph unavailable và target dài nhất: demo, graph counts, truncation và prompt hash khớp snapshot đã lưu.
- 25 kiểm tra PDG thật: xác minh ID/code, slicing và renderer raw/verbalized nằm trong cap.
- Confusion matrix và metric của 16 arm cũ đã đối chiếu prediction; các cohort ID/nhãn khớp trong từng dataset. Báo cáo lịch sử đã commit riêng 80ea68f.

## Kiểm tra prepare/freeze toàn cohort

Đã chạy thành công Devign Grace-baseline và Full qua run_stage(..., prepare), RUN_INFERENCE=False, trên đủ 2.732 target mỗi arm; cả hai đã freeze. Baseline v2 đối chiếu toàn bộ prompt hash và selected demo bằng đúng snapshot baseline đã lưu (không chỉ 142 mẫu replay).

- Baseline: 120 graph unavailable, tương đương source snapshot.
- Full: 121 prompt graph unavailable. PDG đầu vào có 120 graph unavailable; C6 có 272 reverse-reachable slice và 2.340 trường hợp không có sink nên dùng whole PDG prefix. Một slice không còn cạnh nên renderer baseline cũng đánh dấu unavailable; không tạo cạnh bù. Tất cả 2.732 target vẫn được giữ.
- Không gọi encoder, Joern hay Vertex. Output mới trong test_v2/, cache ranking/PDG offsets trong _v2/. Cache nặng được đọc tại chỗ.
- Checksum các frozen input Devign ban đầu vẫn khớp sau khi chuẩn bị v2. Entry point Reveal nạp runner chung thành công.

## Giới hạn

Chưa gọi Vertex cho v2 và chưa có metric v2. Reveal baseline chưa có freeze.json tại thời điểm kiểm tra; runner v2 và notebook đã nối cùng implementation nhưng chưa thể đối chiếu cache full Reveal. Khi baseline notebook hoàn tất, Run All notebook v2 sẽ kiểm tra và dùng cache sẵn có.

Các file full_cai_tien_pipeline.py được giữ nguyên bytes trong lần sửa này vì là helper đã freeze của baseline (bao gồm notebook Reveal đang chạy). Các notebook Full và runner No-C/Plus-C hiện đi qua code_based_runner.py.

C6 dùng PDG có sẵn theo lựa chọn của người dùng; đây là thay đổi nguồn biểu diễn graph so với cache legacy baseline, có ghi trong manifest. Plus-C8 giữ một demo nên không có hiệu ứng diversity; không đổi ngân sách demo để tạo hiệu ứng giả.

Lệnh kiểm tra local (không gọi API):

```bash
python Graduation-Project/Ablation_V2/Devign/Ablations/validate_code_based_v2.py --real-cache devign
python Graduation-Project/Ablation_V2/Devign/Ablations/validate_code_based_v2.py --prepare-arm grace_baseline --prepare-arm full
```
