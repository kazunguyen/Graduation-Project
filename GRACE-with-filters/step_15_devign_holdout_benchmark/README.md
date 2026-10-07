# Step 15 — Devign outer-test holdout benchmark

Step 15 chạy pipeline giống Step 14 trên **Devign outer test** (2,715 mẫu),
nhưng không train lại model và không dùng nhãn test trước cell đánh giá cuối.

Step 15 không có notebook GPU riêng vì Devign đã có BGE/static feature cache,
prefilter predictions và retrieval candidates được tạo từ Step 03–07. GPU ở
Step 14 chỉ cần để materialize feature cho code Reveal mới. Ở Step 15, các
artifact đó được kiểm tra hash rồi tái sử dụng; chạy lại GPU sẽ chỉ tốn thời
gian và tạo một experiment khác, không làm benchmark công bằng hơn.
Các artifact đã thành công được tái sử dụng:

- prefilter bundle và policy Step 05;
- Devign test units Step 07;
- retrieval candidates Step 07, đã kiểm tra chỉ dùng outer-train demos;
- reliability bundle Step 09;
- direct-flip policy Step 13.

Cell Step 15.00 ghi hai loại artifact riêng: input inference không có `target`,
và `step_15_00_devign_holdout_labels.sealed.jsonl` chỉ dùng ở cell đánh giá
cuối. Manifest ghi `test_labels_embargoed: true` cùng SHA-256 của file nhãn.

GraphVerb được chạy bằng adapter Step 14 v2 (`joern-parse --output` rồi
`joern-export --format neo4jcsv`). Runner sẽ fail nếu graph là placeholder.

Mở notebook:

```text
step_15_devign_holdout_benchmark/notebooks/01_devign_holdout_full_pipeline.ipynb
```

Chạy các cell theo thứ tự. Cell Step 15.08 đặt `RUN_LLM=False` mặc định; kiểm
tra số request và trạng thái binary trước. Nếu có `parse_failed` hoặc thiếu
response, đặt tạm `RUN_LLM=True` hoặc chạy lại CLI với `--resume`; runner chỉ
retry request lỗi. Sau khi preflight báo đủ response `ok`, mới chạy cell
Step 15.09–13.
Đây là workload Vertex mới (thường khoảng 2,690 request, tùy policy frozen),
không tự động chạy trong repository.

Kết quả cuối nằm trong:

```text
step_15_devign_holdout_benchmark/output/step_15_13_evaluation_v1/
```

Không tối ưu threshold trên tập này. Nếu thay đổi model, prompt, retrieval,
GraphVerb hoặc policy, tạo experiment version mới và quay lại validation.
