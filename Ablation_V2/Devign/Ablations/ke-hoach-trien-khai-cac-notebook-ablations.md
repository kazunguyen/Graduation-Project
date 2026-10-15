> Tài liệu/kết quả lịch sử của implementation cũ. Notebook hiện chạy code-based v2; xem [README.md](README.md) cho định nghĩa hiện tại. Các metric dưới đây không phải kết quả v2.

# Kế hoạch triển khai các notebook ablation Devign

Ngày lập: 2026-10-12  
Phạm vi: Devign, đánh giá trên canonical test set đã freeze.

## Mục tiêu

Đo tác động riêng của từng cải tiến GRACE lên cùng một pipeline đầy đủ. Mỗi arm ablation phải giữ mọi yếu tố khác giống hệt cấu hình **Full cải tiến** và chỉ vô hiệu hóa đúng một cải tiến. Đây là thiết kế *leave-one-improvement-out*.

MCC (C4) không có notebook bật/tắt riêng vì đó là metric báo cáo, không thay đổi quá trình retrieval, prompt hay dự đoán.

## Bộ notebook cần có

Tổng cộng có **8 notebook**: một notebook Full cải tiến đã có và bảy notebook ablation cần bổ sung.

| Arm | Notebook | Thay đổi duy nhất so với Full cải tiến | Cải tiến bị tắt |
|---|---|---|---|
| Full | `Full-cai-tien/full_cai_tien_devign.ipynb` | Bật toàn bộ C1, C2, C3, C5, C6, C7, C8; báo cáo cả MCC | Không có |
| A1 | `No-C1-hybrid-retrieval/no_c1_hybrid_retrieval_devign.ipynb` | Dùng retrieval đối chứng theo contract; không dùng ba tín hiệu hybrid | C1 |
| A2 | `No-C2-stratified-demo-selection/no_c2_stratified_demo_selection_devign.ipynb` | Không ép chọn demo theo từng lớp; vẫn giữ tổng số demo | C2 |
| A3 | `No-C3-GEPA-prompt-optimization/no_c3_gepa_prompt_optimization_devign.ipynb` | Dùng prompt gốc đã freeze thay cho instruction GEPA đã freeze | C3 |
| A5 | `No-C5-graph-verbalization/no_c5_graph_verbalization_devign.ipynb` | Không đưa GraphVerb/graph text vào prompt | C5 |
| A6 | `No-C6-graph-slicing/no_c6_graph_slicing_devign.ipynb` | Vẫn GraphVerb, nhưng verbalize graph view không slice | C6 |
| A7 | `No-C7-security-cot/no_c7_security_cot_devign.ipynb` | Bỏ instruction security-aware/CoT ẩn; format verdict giữ nguyên | C7 |
| A8 | `No-C8-mmr-demo-selection/no_c8_mmr_demo_selection_devign.ipynb` | Vẫn stratified theo lớp nhưng xếp demo theo relevance, không MMR | C8 |

## Quy tắc chung bắt buộc

- Dùng đúng canonical test manifest: `../../Contract/devign_test_manifest.json`; không tạo split mới, không shuffle, không thay đổi record order.
- Mọi notebook phải đọc cùng code/CPG/GraphVerb canonically aligned theo `record_id` và `code_sha256`.
- Chỉ được chạy test sau khi cấu hình của arm đã freeze. Không dùng nhãn test cho retrieval, prompt optimization, threshold selection hay lựa chọn arm.
- Giữ nguyên model, temperature, seed, max tokens, parser verdict, retry policy, output schema và metric evaluator.
- Giữ tổng số demonstration, candidate-pool size và giới hạn prompt token cố định, trừ khi chính factor đang bị tắt quyết định giá trị đó.
- Xuất đầy đủ prediction theo `record_id`, manifest cấu hình, coverage/invalid rate, confusion matrix, Accuracy, Precision, Recall, F1, Balanced Accuracy và MCC.
- Không dùng legacy V2 graph/demonstration JSON theo vị trí dòng. Chỉ dùng artifact có hash alignment với canonical Devign test.

## Định nghĩa control cho từng ablation

### A1 — Không C1: hybrid retrieval

Thay hybrid retrieval bằng selector đối chứng đơn giản đã định nghĩa trong contract. C2, C8 và số demo vẫn hoạt động trên candidate pool của selector đó. Arm này đo lợi ích của tín hiệu hybrid, không đồng thời xóa stratification hay MMR.

### A2 — Không C2: stratified demonstration selection

Không chia lựa chọn theo vulnerable/non-vulnerable. Chọn số demo bằng Full arm từ một ranking chung, label-blind. C8 vẫn được áp dụng như diversity reranking trên candidate set chung; không được thay đổi tổng số demo.

### A3 — Không C3: DSPy/GEPA prompt optimization

Thay optimized instruction đã freeze bằng prompt gốc đã freeze trong Contract. Các phần prompt còn lại, demonstration, graph context, output schema và hidden reasoning policy phải giữ nguyên.

### A5 — Không C5: graph verbalization

Không đưa graph text, node hoặc edge vào prompt. CPG/GraphVerb vẫn có thể được đọc để audit coverage nhưng không được ảnh hưởng đến prompt hay prediction. C6 theo đó không có hiệu lực trong arm này; đây là hệ quả cấu trúc, không phải thay đổi factor thứ hai.

### A6 — Không C6: graph slicing

Vẫn tạo và đưa GraphVerb vào prompt, nhưng dùng graph view không slice. Cần áp dụng cùng giới hạn node/edge/token theo một quy tắc cố định để không biến ablation thành phép so sánh độ dài prompt không kiểm soát.

### A7 — Không C7: security CoT

Bỏ instruction yêu cầu phân tích source/sink, data-flow, guards và error paths. Không yêu cầu model in chain-of-thought; chỉ thay instruction ẩn. Verdict cuối vẫn dùng đúng binary output parser của Full arm.

### A8 — Không C8: MMR demo selection

Giữ C2: candidate/demo vẫn được chọn theo từng lớp. Trong mỗi lớp, dùng relevance ranking thay cho công thức MMR `0.6 * relevance - 0.4 * diversity`. Số demo mỗi lớp, pool size và thứ tự ghép prompt phải được freeze.

## Trình tự triển khai và chạy

1. Hoàn tất re-extraction CPG/PDG và GraphVerb; xác minh `graph_status=joern_exported`, node/edge parse được, có coverage report cho canonical test.
2. Freeze artifact CPG/GraphVerb, test manifest, prompt gốc, optimized instruction C3 và configuration Full arm.
3. Chạy notebook Full cải tiến để tạo baseline đối chứng và lưu prediction/manifest.
4. Tạo bảy notebook từ cùng một template/pipeline chung, mỗi notebook chỉ ghi một override factor tương ứng A1, A2, A3, A5, A6, A7 hoặc A8.
5. Chạy từng arm trên đúng test manifest; không thay config sau khi đã bắt đầu một arm.
6. Tổng hợp bảng Full vs. từng arm, gồm chênh lệch metric, coverage, invalid rate và confidence interval/seed variation nếu ngân sách chạy cho phép.

## Điều kiện nghiệm thu

- Có chính xác 8 manifests: Full và bảy arm A1/A2/A3/A5/A6/A7/A8.
- Mỗi manifest ghi rõ `disabled_improvement` (hoặc `none` cho Full), commit/config hash, model parameters, source artifact hashes và test-manifest hash.
- Prediction của mọi arm phủ cùng tập `record_id` test; record thiếu phải được ghi explicit status, không âm thầm bỏ qua.
- Mọi claim về C5/C6 chỉ được đưa ra nếu GraphVerb của đúng record có CPG/PDG thật và parser thu được node/edge khác rỗng.

## Trạng thái triển khai — 2026-10-12

Đã tạo runner chung `ablation_runner.py` và bảy notebook entrypoint. Các notebook chưa chạy inference; mỗi notebook mặc định chọn full frozen Devign test và ghi output tách biệt dưới thư mục arm của nó.

| Arm | Trạng thái notebook | Control đã freeze |
|---|---|---|
| A1 / No C1 | Đã tạo | Code-token Jaccard thay tri-signal hybrid; C2/C8 giữ nguyên. |
| A2 / No C2 | Đã tạo | Bốn demo từ ranking chung label-blind; MMR giữ nguyên. |
| A3 / No C3 | Đã tạo | Prompt gốc freeze thay GEPA instruction. |
| A5 / No C5 | Đã tạo | Không đưa graph context vào prompt; vẫn audit CPG/GraphVerb. |
| A6 / No C6 | Đã tạo | Whole-CPG GraphVerb với cap cố định 40 nodes/60 edges thay sink slice. |
| A7 / No C7 | Đã tạo | Bỏ hidden security reasoning instruction; output contract giữ nguyên. |
| A8 / No C8 | Đã tạo | Chọn relevance trong từng lớp thay MMR; vẫn 2 demo mỗi lớp. |
