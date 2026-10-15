# Sửa ngân sách graph — 2026-10-13

Theo yêu cầu của người dùng, contract dùng trần graph thống nhất với execution hiện có:

| Tham số | Bản khai báo cũ | Revision hiện tại |
|---|---:|---:|
| graph_nodes_max | 25 | 40 |
| graph_edges_max | 25 | 80 |

Revision: `evaluation_contract_v2_graph40x80_20261013`. Giữ `contract_version: evaluation_contract_v2` vì schema/API không đổi. Shared contract và hai snapshot Devign/ReVeal được đồng bộ byte-for-byte.

Đã kiểm tra toàn bộ 16 bộ prompt test có sẵn, tổng cộng 40.048 prompt: tám arm Devign (2.732/arm), tám arm ReVeal (2.274/arm). Full và các arm giữ sliced GraphVerb đạt tối đa 40 node/80 edge; No-C6 whole-CPG đạt 40/60; No-C5 bỏ graph. Tất cả nằm trong trần mới. Số được đếm trong danh sách node/edge của graph context sau khi render, không lấy `slice_node_count` của graph chưa cắt; mô tả sink là summary riêng.

Đây là **trần tối đa**, không yêu cầu mọi prompt có đúng 40/80. Graph nhỏ, graph bị cắt bởi context budget hoặc arm bỏ graph có thể dùng ít hơn. No-C6 lịch sử có cap riêng 60 edge; việc nới trần chung không khiến những prompt đó tự có 80 edge và không được mô tả lịch sử là đã dùng cùng cap 80 ở mọi renderer. Điều này vẫn cần được nêu khi diễn giải riêng tác động C6.

Hai baseline Reproduced đọc trực tiếp trần mới khi prepare. Không còn lý do bắt chạy lại Full **chỉ để xử lý sai lệch 25/25 với execution 40/80**. Đây không phải chứng nhận toàn bộ dataset/retrieval/inference contract; các kiểm tra đó vẫn áp dụng riêng.

Hash contract cũ: `7207a21d792debee53de3469f47296231aae8e658a601a358db6d86a5e61e0ca`. Manifest, freeze, prompt, response và metrics của các experiment lịch sử giữ nguyên hash và provenance cũ. Không sửa ngược manifest để nói rằng run cũ đã dùng revision mới. Run mới ghi hash/revision mới; nếu freeze cũ còn tồn tại thì phải prepare/freeze lại trước khi inference bằng config mới.

Audit trước thay đổi: `graph_budget_audit_before_20261013.json`. Audit sau thay đổi: `graph_budget_audit.json`. Chạy lại kiểm tra input mà không gọi LLM:

```bash
python STANDARD_FOR_ALL_INFERENCES/audit_graph_budget.py
```
