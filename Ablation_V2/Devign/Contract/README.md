# Devign ablation contract

Thư mục này là điểm vào dùng chung cho mọi ablation Devign. Contract runtime chính vẫn có nguồn gốc tại `Graduation-Project/STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml`; bản sao trong thư mục này chỉ là snapshot để audit cùng với hash trong manifest.

## Đã đóng gói

- `evaluation_contract.yaml`: contract chung về dataset, split, model, generation, parser, context limit và metrics.
- `prompt_template.txt`: prompt gốc đã freeze cho ablation; output là ký tự cuối `0/1`.
- `prompt_goc_v1_legacy.txt`: prompt baseline lịch sử từ `runs/v1-devign/basep.py`, giữ để đối chiếu chứ không dùng trực tiếp trong benchmark binary.
- `devign_ablation_contract.yaml`: quy tắc riêng cho Devign và yêu cầu graph/ID/hash.
- `validate_devign_artifacts.py`: validator không phụ thuộc thư viện ngoài để kiểm tra record ID, code hash, graph status và GraphVerb.

## Quy tắc sử dụng

1. Target evaluation phải có `record_id`, `code_sha256`; label nằm ngoài target manifest.
2. CPG/GraphVerb chỉ join bằng `record_id` và kiểm tra lại `code_sha256`, không join theo thứ tự dòng.
3. Artefact legacy V2 không được dùng trực tiếp cho canonical ablation nếu validator chưa báo hash alignment.
4. `joern_exported_empty` là export có thể tiếp tục pipeline kỹ thuật, nhưng không phải graph evidence đủ cho claim CPG/GraphVerb.
5. Chọn ablation trên validation; test chỉ dùng sau khi freeze cấu hình.

## Tình trạng hiện tại

- Canonical Devign test có target/CPG ID-stable và đã được materialize ở hai thư mục kế bên.
- Canonical Devign validation mới có 2.604 target sau loại 128 ID dùng cho GEPA validation; graph file hiện có 2.604 `joern_exported_empty`, nên chưa sẵn sàng cho các arm graph.
- Prompt gốc đã freeze; không tự ý dùng prompt V2 history (`Vulnerable`/`Non-vulnerable`) trong benchmark binary hiện tại.

Materialize/kiểm tra lại sau khi sửa Joern parser bằng:

```text
python validate_devign_artifacts.py --targets ... --cpg ... --graphverb ...
```
