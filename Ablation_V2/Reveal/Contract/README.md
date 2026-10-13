# ReVeal ablation contract

Đây là contract dùng chung cho các ablation ReVeal. Nguồn runtime chính là `Graduation-Project/STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml`; file cùng tên tại đây là snapshot để mỗi run lưu provenance/hash.

## Thành phần

- `evaluation_contract.yaml`: snapshot contract chung về dataset, model, inference, parser, context và metrics.
- `reveal_ablation_contract.yaml`: quy tắc join, label sealing và graph admissibility dành cho ReVeal.
- `prompt_template.txt`: template binary `0/1` đã freeze cho bộ ablation.
- `prompt_goc_v1_legacy.txt`: prompt lịch sử từ Reveal V1, giữ để tham khảo. Nó yêu cầu nhãn `Vulnerable`/`Non-vulnerable`, nên không được cắm trực tiếp vào runner binary.
- `reveal_test_manifest.json`: hash cố định của test targets và sealed labels từ V5.
- `validate_reveal_artifacts.py`: kiểm tra ID/hash và khả năng dùng graph.

## Cohort và giới hạn hiện tại

- Test set: 2,274 targets và 2,274 sealed labels.
- Nguồn cohort hiện có: `GRACE_V5_V1_GEPA_Contracted/[src]/01_target_manifest/output/v5_reveal_test_full/`.
- V5 graph file có cùng 2,274 IDs/hash, nhưng cả 2,274 record đều không có node records. 2,045 có edges; 229 PDG rỗng. Vì thế file này chưa đạt điều kiện CPG cho GraphVerb/graph claim.
- Không có GraphVerb canonical ReVeal nào được xác nhận alignment tại thời điểm tạo scaffold. Không lấy GraphVerb từ external test hay V2 theo vị trí dòng.
- Test đã được đánh giá ở V5; metrics cũ chỉ dùng 604 response hợp lệ, 1,670 response invalid. Giữ nguyên frozen cohort để so sánh có kiểm soát, đồng thời ghi rõ lịch sử test reuse trong mọi báo cáo.

## Quy tắc

1. Join targets, labels, CPG và GraphVerb bằng `record_id`, xác thực lại `code_sha256`.
2. Labels chỉ mở ở evaluator; không đưa label test vào retrieval hay prompt.
3. Mọi ablation dùng cùng 2,274 target IDs, model, parser và inference parameters.
4. `joern_exported` chỉ admissible nếu parser thực sự thu được nodes và edges. Status không thay cho nội dung graph.
5. Không chạy graph arms C5/C6 cho claim graph cho tới khi re-extraction qua validator.
6. `prompt_goc_v1_legacy.txt` chỉ là tư liệu lịch sử; baseline C3 phải dùng prompt đã chuẩn hóa về output `0/1` và freeze hash trước test.
