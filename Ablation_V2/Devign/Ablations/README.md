> Active context run (v3): the 16 local arm notebooks now write to `test_v3/`, with derived ranking/PDG caches in `Ablations/_v3/`. Prepare and freeze `Reproduced-Code-Based/devign/test_v3/` first. The v2 paths below describe historical runs.

# Ablations trên nền Reproduced-Code-Based — v2

Các notebook Full-cai-tien, No-C, Grace-baseline và Plus-C hiện gọi runner code-based v2. Chọn kernel WSL, Restart Kernel, rồi Run All. Đặt RUN_INFERENCE=False để chỉ chuẩn bị/freeze; True gọi Vertex theo contract với 10 worker.

Runner dùng implementation chung ở Devign/Ablations/code_based_runner.py; Reveal nạp cùng module, không sao chép pipeline hay cache nặng. full_cai_tien_pipeline.py được giữ làm helper contract/fit_prompt/evaluator của baseline đã freeze; notebook Full hiện gọi runner v2.

## Cache và output

- test/ và các cache lần cũ được giữ nguyên; ket-qua-so-sanh.md là kết quả lịch sử của pipeline cũ.
- Mỗi arm ghi vào thư mục arm/test_v2/. Cache ranking checkpoint và PDG byte offsets mới nằm trong Ablations/_v2/.
- Đọc tại chỗ Reproduced-Code-Based/shared_cache/codet5, projections và joern. Không copy vector/CPG và không gọi encoder hay Joern lại.
- Cần Reproduced-Code-Based/<dataset>/test/run_manifest.json và freeze.json hoàn tất. Reveal chưa sẵn sàng thì dừng với thông báo chờ notebook baseline hoàn tất rồi chạy lại; không thay đổi notebook đang chạy.
- Kiểm tra toàn bộ frozen input, vector checksum/shape/per-vector ID/code, candidate cohort, projection checksum và semantic ranking, feature fingerprint/CPG checksum. Cache sai bị từ chối.
- Inference dùng implementation baseline, prompt hash/inference fingerprint và checkpoint fsync. Freeze v2 còn khóa runner, GEPA và PDG dùng trong arm; evaluation đòi completion khớp freeze.

## Định nghĩa các thay đổi

Nền giữ CodeT5 CLS (768 chiều), whitening fit trên train, IP, common top-50 và semantic top-5 đã có. Khi không bật cải tiến nào, runner kiểm tra prompt hash và demo bằng đúng baseline đã lưu trên toàn cohort. C4 luôn là evaluator chung.

| Thành phần | Khi tắt | Khi bật |
|---|---|---|
| C1 | Rerank native 0.7 lexical + 0.3 syntax (tham số lấy từ baseline) | Rerank cùng semantic top-5 bằng code/call/guard Jaccard 0.55/0.30/0.15 |
| C2 | Một demo theo native baseline | Bốn demo, ưu tiên 2 mỗi nhãn trong semantic top-5; thiếu class thì bù từ chính shortlist và ghi fallback |
| C3 | Instruction baseline nguyên văn | Instruction GEPA đã freeze, kiểm tra provenance không dùng test |
| C5 | Raw graph renderer baseline | Verbalize cùng graph với cùng cap contract; cache legacy vẫn ghi thiếu node-to-edge mapping |
| C6 | Graph từ shared Joern cache baseline | Đọc PDG đã xuất, xác minh ID/code hash rồi reverse-reachable sink slice; không cần C5 để slice raw graph |
| C7 | Instruction baseline/C3 | Thêm security CoT ẩn; output vẫn đúng contract 0/1 |
| C8 | Thứ tự relevance | MMR 0.6 relevance − 0.4 token diversity, giữ demo budget C2 quyết định |

Full bật C1/C2/C3/C5/C6/C7/C8. Mỗi No-C chỉ tắt thành phần tương ứng. Mỗi Plus-C chỉ bật thành phần tương ứng; Plus-C6 không tự bật C5.

**C6:** theo lựa chọn của người dùng, dùng PDG có ánh xạ node–cạnh đã xuất trước đó. Khi baseline dùng joern_legacy_text_v1, đây là thay đổi cả nguồn biểu diễn graph, không phải phép slicing thuần trên cùng graph legacy. Manifest và từng prompt ghi graph_source, PDG checksum, slice_status. Không có sink thì dùng PDG prefix với trạng thái no_sink_whole_prefix; graph rỗng vẫn graph unavailable và mẫu vẫn được đánh giá. Slice không còn cạnh cũng bị renderer baseline đánh dấu unavailable; manifest thống kê số prompt unavailable thực tế.

**C8:** baseline chỉ có một demo nên Plus-C8 có cùng lựa chọn với baseline; không có diversity để tối ưu. Đây là hệ quả của việc giữ demo budget native. Đánh giá hiệu ứng MMR bằng Full so với No-C8 khi C2 bật nhiều demo. C2 cũng có thể đổi effective class balance khi semantic top-5 không đủ mỗi nhãn; fallback được ghi từng target.

Không chạy lại Vertex chỉ để kiểm tra implementation. Kết quả v2 chỉ được báo sau khi thực thi và evaluation hoàn tất; không gắn nhãn code-based cho metric cũ.

Chi tiết kiểm tra: [VALIDATION_V2.md](VALIDATION_V2.md).

## Chuẩn bị retrieval trên Google Colab

Notebook chạy prepare/freeze cho đủ 16 arm trên CPU: [Colab/devign_retrieval_colab.ipynb](Colab/devign_retrieval_colab.ipynb). Tạo gói cache tối thiểu bằng `python Colab/build_colab_bundle.py`, tải `Colab/devign_retrieval_bundle.tar.gz` lên Google Drive rồi chạy notebook. Runner hiện xử lý target tuần tự; `workers` chưa bật song song trong stage prepare.
