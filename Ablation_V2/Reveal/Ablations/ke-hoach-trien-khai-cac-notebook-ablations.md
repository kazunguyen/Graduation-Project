> Tài liệu/kết quả lịch sử của implementation cũ. Notebook hiện chạy code-based v2; xem [README.md](README.md) cho định nghĩa hiện tại. Các metric dưới đây không phải kết quả v2.

# Kế hoạch triển khai notebook ablation ReVeal

Ngày lập: 2026-10-12
Phạm vi: ReVeal, frozen test cohort hiện có gồm 2,274 mẫu.

## Mục tiêu

Thực hiện leave-one-improvement-out tương tự Devign. Mỗi arm giữ nguyên các yếu tố còn lại và chỉ tắt một cải tiến. C4 (MCC) là metric, không tạo arm tắt riêng.

## Danh sách notebook dự kiến

| Arm | Notebook | Thay đổi duy nhất |
|---|---|---|
| Full | `Full-cai-tien/full_cai_tien_reveal.ipynb` | Bật C1, C2, C3, C5, C6, C7, C8; báo cáo C4. |
| A1 | `No-C1-hybrid-retrieval/no_c1_hybrid_retrieval_reveal.ipynb` | Tắt tri-signal hybrid retrieval. |
| A2 | `No-C2-stratified-demo-selection/no_c2_stratified_demo_selection_reveal.ipynb` | Tắt lựa chọn demo theo lớp; giữ tổng demo. |
| A3 | `No-C3-GEPA-prompt-optimization/no_c3_gepa_prompt_optimization_reveal.ipynb` | Dùng prompt gốc đã freeze thay instruction GEPA. |
| A5 | `No-C5-graph-verbalization/no_c5_graph_verbalization_reveal.ipynb` | Bỏ graph context khỏi prompt. |
| A6 | `No-C6-graph-slicing/no_c6_graph_slicing_reveal.ipynb` | Dùng GraphVerb whole-graph có cap cố định thay sink slice. |
| A7 | `No-C7-security-cot/no_c7_security_cot_reveal.ipynb` | Bỏ hidden security reasoning instruction. |
| A8 | `No-C8-mmr-demo-selection/no_c8_mmr_demo_selection_reveal.ipynb` | Giữ stratification, bỏ MMR. |

## Protocol

- Dùng target IDs và thứ tự trong `Contract/reveal_test_manifest.json`; không shuffle hay tạo split mới.
- Test cohort có nguồn tại V5 và đã được chạy trước đây. Kết quả mới phải ghi rõ đây là lần đánh giá lại, không phải test chưa từng được sử dụng.
- Dùng labels tách khỏi targets. Labels chỉ mở evaluator; không dùng cho retrieval, prompt tối ưu hay lựa chọn arm.
- Contract pin model Qwen3 Coder 480B, temperature 0, seed 42, 256 output tokens, retry/parser và context limit 8,192. Giữ nguyên giữa arms.
- Chỉ chạy Full/arm sau khi freeze trên validation. Ghi SHA của cohort, prompt, GEPA, CPG/GraphVerb, contract và commit vào manifest.
- C5/C6 chưa sẵn sàng: graph file V5 có 2,045 status `joern_exported` nhưng không có node record; còn 229 status `joern_exported_empty`. Không bắt đầu graph-claim inference cho tới khi re-extraction tạo node/edge thực và validator đạt.
- Tạo 8 manifest (Full + 7 arms), prediction theo `record_id`, confusion matrix, accuracy, precision, recall, F1, balanced accuracy, MCC và invalid rate.

## Phụ thuộc hiện trạng

1. Frozen test targets/labels đã có: 2,274/2,274, hash nằm trong `Contract/reveal_test_manifest.json`.
2. CPG V5 ID/hash khớp cohort, nhưng parse hiện tại không có nodes; cần tái trích xuất/parse trước C5/C6.
3. Chưa có GraphVerb canonical được xác nhận ID/hash-aligned.
4. V5 GEPA artifact có manifest cho train/validation và ghi `test_used_for_optimization=false`; trước khi dùng phải audit hash và provenance gọn vào manifest run.
5. V5 test inference cũ có invalid rate 73.44%; runner mới cần lưu raw responses và báo invalid trên đủ 2,274 record.

## Trạng thái triển khai — 2026-10-13

Đã tạo runner chung `ablation_runner.py` và bảy notebook entrypoint A1/A2/A3/A5/A6/A7/A8. Full pipeline đang được người dùng chạy; các notebook ablation chưa chạy inference. Mỗi arm ghi output riêng dưới thư mục của arm, không ghi đè Full. Runner tuần tự hóa các arm bằng lock liên kernel, ghi checkpoint inference sau từng record để resume, và đặt retrieval worker = 1. Chờ Full kết thúc trước khi chạy arm vì Full hiện tại không dùng lock này.

| Arm | Notebook | Control |
|---|---|---|
| A1 / No C1 | Đã tạo | Code-token Jaccard thay tri-signal hybrid; C2/C8 giữ nguyên. |
| A2 / No C2 | Đã tạo | Bốn demo từ ranking label-blind chung; MMR giữ nguyên. |
| A3 / No C3 | Đã tạo | Prompt gốc frozen thay GEPA instruction. |
| A5 / No C5 | Đã tạo | Graph context bỏ khỏi prompt; CPG/GraphVerb vẫn audit. |
| A6 / No C6 | Đã tạo | Whole-CPG GraphVerb, cap 40 nodes/60 edges, thay sink slice. |
| A7 / No C7 | Đã tạo | Bỏ hidden security reasoning instruction. |
| A8 / No C8 | Đã tạo | Relevance trong từng lớp thay MMR; vẫn 2 demo/lớp. |

Không tạo No-C4 vì MCC là metric báo cáo. Bảy notebook dùng đúng Reveal test manifest 2,274 mẫu, `dataset='reveal'`, `split='test'`, và yêu cầu chạy đủ cohort (`max_targets=None`).
