# Devign CPG artefacts

`devign_test_cpg.jsonl` là CPG export theo canonical V3 test manifest, join được bằng `record_id` và kiểm tra bằng `code_sha256`. Nó được copy từ:

`Graduation-Project/GRACE_V3_EnhancedV1_Contracted/[src]/02_graph_evidence/output/v3_devign_test_full/graphs.jsonl`

Kiểm kê canonical test:

- 2.732 records.
- 2.612 record có `graph_status=joern_exported`.
- 120 record có `joern_exported_empty`.
- Cần lưu ý: audit parser hiện tại cho thấy cả 2.612 record exported đều có `nodes=[]`; edge có dữ liệu. Vì vậy file này đủ để audit/reproduce pipeline kỹ thuật, nhưng chưa đủ để claim GraphVerb/graph slicing có node semantics.

`devign_validation_graphs.jsonl` là output ablation validation hiện tại: 2.604/2.604 records `joern_exported_empty`, chỉ giữ để truy vết lỗi và không được dùng làm graph evidence.

Schema tối thiểu nằm trong `schema.json`. Không join CPG với dữ liệu cũ theo row index.
