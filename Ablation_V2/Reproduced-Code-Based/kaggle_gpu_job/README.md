# Kaggle GPU cho hai reproduction profiles

Upload `grace-kaggle-gpu.ipynb` lên Kaggle, bật GPU và Internet, Run All.
Notebook tự chứa source/manifest; không cần upload repo hoặc payload cloud.
Mặc định chạy Devign rồi ReVeal, đủ train/validation/test đúng HF commit và SHA256.

| Dataset | Train | Validation gốc đầy đủ | Test |
| --- | ---: | ---: | ---: |
| Devign | 21854 | 2732 | 2732 |
| ReVeal | 18187 | 2273 | 2274 |

Devign còn xuất một cache validation 2604 ID đúng cohort Full/GEPA cũ. Không dùng
2604 thay cho việc tải/encode validation đầy đủ. Tất cả cache có ID và code hash
theo đúng thứ tự canonical. Labels không được đọc vào worker embedding/projection.

CodeT5: FP32, seed42, max512 tokens, masked mean; một GPU, dùng chung cho code/paper.
Không truncate source code theo giới hạn prompt trước khi tokenizer CodeT5 xử lý.
Checkpoint batch mặc định mỗi 50 batch, tự giảm batch khi OOM. Prefix đã checkpoint
được kiểm tra checksum trước khi resume. Runtime phải khớp để resume partial matrix.
Cache hoàn tất được xác minh shape, dtype, finite values, ID/code hash và file SHA.
Khi đổi batch/GPU/runtime, số thực có thể khác chút dù cùng weights và phép tính;
runtime được lưu trong metadata, không khẳng định bit-identical với CPU/tác giả.

Whitening train-only, sklearn Barnes–Hut t-SNE và cache projection dùng đúng hàm
`Pipeline.semantic_candidates` đã nhúng, chạy CPU trong Kaggle. t-SNE GPU là thuật
toán/backend khác nên không được tự thay vào baseline. Semantic ranking top50 nhỏ,
AST/SimSBT/Joern là tác vụ CPU. Qwen trong contract chạy Vertex API; notebook này
không thay backbone bằng một model local nhỏ trên Kaggle.

Download ZIP và sidecar JSON cùng tên, ví dụ `grace_kaggle_all.zip` và
`grace_kaggle_all.json`. Milestone Devign có thể import riêng nếu Reveal chưa xong.
Trong WSL tại root repo:

```bash
python3 Graduation-Project/Ablation_V2/Reproduced-Code-Based/kaggle_gpu_job/import_results.py /path/to/grace_kaggle_all.zip --verify-only
python3 Graduation-Project/Ablation_V2/Reproduced-Code-Based/kaggle_gpu_job/import_results.py /path/to/grace_kaggle_all.zip
```

Importer kiểm tra contract, source engine, checkpoint, bytes dataset local, ID/code
hash canonical, các file artifact và lineage projection trước khi publish. Nếu cache
cũ cùng key nhưng khác bytes, importer backup vào `imports/<timestamp>/` rồi thay
thế dưới khóa pipeline. Cache dùng chung nằm ở `Reproduced-Code-Based/shared_cache`;
notebook paper local dùng cùng đường dẫn, không cần import lần hai.

Resume trong session hiện tại tự động. Resume session khác: lưu folder
`grace_kaggle_output` thành Kaggle Dataset, Add Input và đặt `RESUME_FROM` tới folder
đó. ZIP milestone chỉ chứa cache hoàn tất; muốn resume giữa batch cần lưu cả
`checkpoints` và `.partial.npy` trong folder Output. Kaggle có thể mất working files
nếu session bị dừng trước khi bạn lưu Output.

Tái tạo notebook sau khi sửa worker/engine bằng `python build_notebook.py`. Builder
dùng pinned model/cohort manifest hiện có trong `gpu_embedding_job/runtime/payload`;
notebook đã build không phụ thuộc folder runtime này khi chạy Kaggle.

Đã kiểm tra offline sáu split bằng Parquet gốc đã hash, ordered cohort identities,
schema notebook và cú pháp code cells. Chưa chạy GPU Kaggle trong môi trường local.
