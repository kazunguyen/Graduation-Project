# Devign GraphVerb artefacts

`devign_test_graphverb.jsonl` được sinh từ canonical Devign test CPG bằng đúng view `verbalized_slice` của shared V3/V4 pipeline. Nó có stable `record_id`, `code_sha256`, `graph_status` và `graphverb`.

Kiểm kê:

- 2.732 records tương ứng canonical V3 test.
- 2.612 records được tạo từ graph status `joern_exported`, nhưng parser hiện tại không giữ được node; kiểm tra file cho thấy cả 2.732 GraphVerb đều rơi vào nhánh `no candidate node found` hoặc graph-empty message.
- 120 records mang trạng thái graph rỗng; các dòng này không phải bằng chứng GraphVerb hợp lệ.
- Validation hiện tại chưa có GraphVerb admissible vì 2.604 CPG đều `joern_exported_empty`.

File `schema.json` mô tả contract tối thiểu. Trước mỗi ablation phải chạy validator trong `../Contract/validate_devign_artifacts.py`; nếu exit code khác 0 thì không báo cáo arm graph như một cải tiến đã được kiểm chứng.

Artefact V2 history có đủ trường `graph_verbal` cho 2.733/2.733 dòng nhưng là positional JSON, không có canonical ID và chỉ 277/2.733 code hash khớp V3. Nó được giữ ở nguồn cũ để audit, không copy thành dữ liệu canonical ở đây.
