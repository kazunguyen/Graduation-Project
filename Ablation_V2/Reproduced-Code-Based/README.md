> Active context run (v3): the local reproduction notebooks use the shared 24,000 UTF-8 byte prompt cap. This profile writes to `<dataset>/test_v3/`; previous `<dataset>/test/` artifacts remain historical.

# GRACE reproduced code-based theo contract

Điểm vào: `full-pipeline.ipynb`, hoặc `devign/full-pipeline.ipynb` và `reveal/full-pipeline.ipynb`. Engine dùng chung với `Reproduced-Paper-Based`, tách output theo profile/dataset/split.

Đọc `RESEARCH.md` để biết sự khác nhau giữa paper, source và các thích nghi bắt buộc bởi contract. Tên code-based chỉ profile thuật toán; source gốc thiếu checkpoint, whitening module và preprocessing classification nên không tuyên bố tái lập bit-for-bit.

Các stage:

```bash
python reproduction_pipeline.py audit --dataset devign --split test
python reproduction_pipeline.py rebuild-full-retrievals --dataset reveal --split test --workers 4
python reproduction_pipeline.py prepare --dataset devign --split validation --max-targets 2
python reproduction_pipeline.py prepare --dataset devign --split test
python reproduction_pipeline.py freeze --dataset devign --split test
python reproduction_pipeline.py infer --dataset devign --split test --inference-workers 10
```

Đổi `--dataset reveal` cho ReVeal; profile paper gọi entry point trong thư mục bên cạnh hoặc thêm `--variant paper`. Mọi tham số, bao gồm `--max-targets`, phải giữ nguyên giữa prepare/freeze/infer. Test không cho phép subset.

Runtime đã tìm thấy: WSL Python `/usr/bin/python3`, Joern `/home/yungn/tools/joern/y/joern-cli` (4.0.623); cũng có venv `/home/yungn/.venvs/lab-thay-tho-grace-v3`. Chọn **kernel venv WSL hiện có → Restart Kernel → Run All**. Notebook chạy trực tiếp trong kernel được chọn, in đường dẫn Python và Joern ở cell cấu hình. Có thể đặt `JOERN_HOME` để chọn đúng bản.

Chạy từng notebook một vì có khóa bảo vệ shared cache; không cần khởi động batch khi chạy thủ công. Run All lại dùng cache/checkpoint hợp lệ. Đây là cấu hình cho workspace và WSL hiện tại, không phải notebook Kaggle độc lập.

Dependencies: Python 3.10+, PyYAML, pyarrow, numpy, torch, transformers, scikit-learn, rapidfuzz, google-genai. CodeT5 cần checkpoint local `Salesforce/codet5-base`, hoặc `--model-dir /path/to/checkpoint`; engine hash weights/config/tokenizer trước khi dùng. Không tự tải một revision trôi nổi. Vertex cần `VERTEX_PROJECT` và `VERTEX_LOCATION` ở stage infer.

Notebook hiện được cấu hình full test với `RUN_PREPARE=True`, `FREEZE=True`, `RUN_INFERENCE=True`, `MAX_TARGETS=None`; `MODEL_DIR` trỏ tới checkpoint đã tải trong `kaggle_gpu_job/downloads/quangdung1111-grace-kaggle-gpu-ipynb/downloads/model`. Preparation dùng lại cache embedding/projection hợp lệ của hai profile; AST/CPG còn thiếu vẫn được tạo. Run All sẽ gọi Vertex sau prepare và freeze.

`INFERENCE_WORKERS=10` điều khiển riêng số request Vertex AI đồng thời; `WORKERS=4` dành cho Joern. Mỗi worker inference giữ client riêng, retry theo contract; một luồng ghi và fsync checkpoint khi từng request hoàn thành. Resume bỏ qua response có prompt hash/inference fingerprint khớp; file kết quả cuối được xếp theo thứ tự target. Tốc độ thực tế còn phụ thuộc quota và độ trễ Vertex. CLI có tùy chọn `--inference-workers` (mặc định 10).

Nếu `candidates()` báo `Recomputed Full initial pool differs from cached pool`, chạy `rebuild-full-retrievals` một lần trên coordinator. Stage này nâng cache Full ReVeal test sang retrieval schema lưu record ID duy nhất, tái tạo retrieval/prompts Full nhưng **không gọi Vertex**. Sau đó dùng chung các artifact Full mới cho mọi profile/máy trước khi so sánh.

Để parse Joern trên nhiều máy, mỗi máy cần checkout cùng revision, cùng dataset/model/contract và cache cục bộ riêng. Chạy cùng `prepare` với `--joern-shard-count N`, dùng `--joern-shard-index` lần lượt từ 0 đến N-1, và giữ nguyên variant/dataset/split/workers. Shard được chia theo `code_sha256`; mỗi lượt xuất `joern_shard_*.zip` cùng manifest, không freeze/infer. Chuyển đủ N archive về coordinator, rồi:

```bash
python reproduction_pipeline.py prepare --dataset reveal --split test --workers 4 --joern-shard-index 0 --joern-shard-count 4
# Other machines use indexes 1, 2, and 3 with the identical command/data/model.
python reproduction_pipeline.py merge-joern-shards --joern-shard-archives joern_shard_000.zip joern_shard_001.zip joern_shard_002.zip joern_shard_003.zip
python reproduction_pipeline.py prepare --dataset reveal --split test --workers 4
```

Merge kiểm tra job identity, coverage/ownership của từng hash, fingerprint feature và checksum CPG trước khi nhập cache. Nếu cần parse cả code và paper profile, tạo/merge hai bộ shard riêng; cache graph hoàn chỉnh có thể dùng chung sau đó. Các máy không được cùng ghi vào một `shared_cache` đang chạy.

`devign/test/reuse_audit.json` và `reveal/test/reuse_audit.json` lưu kiểm tra full cohort. Audit khớp source bytes không có nghĩa đã xuất đầy đủ graph hay đã chạy inference.

`VALIDATION.md` ghi rõ những gì đã kiểm tra và những gì chưa chạy. Revision `evaluation_contract_v2_graph40x80_20261013` dùng cap 40 node/80 edge sau khi xác nhận cả 16 arm hiện có đều nằm trong trần này. Hai baseline tự đọc cap mới; không cần chạy lại Full chỉ vì cap 25/25 cũ. Xem `../../STANDARD_FOR_ALL_INFERENCES/GRAPH_BUDGET_AMENDMENT.md` và `RESEARCH.md` cho provenance và ngoại lệ No-C6 lịch sử dùng 40/60.

## RAM và chạy notebook

### Job tuần tự và theo dõi

Từ thư mục gốc workspace, chạy `python Graduation-Project/Ablation_V2/Reproduced-Code-Based/run_batch.py start`; đọc trạng thái bằng cùng lệnh với `status`. Job chạy notebook thật trong kernel WSL mới theo thứ tự Devign code → ReVeal code → ReVeal paper → Devign paper. Mỗi notebook giữ cấu hình full test, Vertex 10 worker, Joern 4 worker.

Trạng thái/heartbeat nằm trong `runs/batch_status.json`, log trong `runs/batch.log`, notebook đã thực thi trong `runs/notebooks/<run_id>/`. Lỗi tạm thời được thử lại tối đa 3 lượt bằng cache/checkpoint hợp lệ; lỗi khác dừng job và lưu traceback để sửa trước khi khởi động lại. Response Vertex đã hết retry không được coi là checkpoint thành công; lượt tiếp theo chỉ gọi lại các request lỗi. Notebook gốc không bị ghi đè.

Pipeline tự nạp cấu hình cho phép từ `.env` của workspace và `Graduation-Project/.env`. Nếu `JOERN_HOME` trong kernel trỏ tới thư mục không tồn tại, pipeline chọn đường dẫn có đủ hai executable Joern từ `.env`; máy hiện tại dùng `/home/yungn/tools/joern/y/joern-cli`.

Sau khi cập nhật engine, chọn **Restart Kernel**, rồi **Run All** để bỏ các module cũ và bộ nhớ/traceback của lượt lỗi. Notebook đã chọn full test, prepare/freeze/inference đều bật, `BATCH_SIZE=4`, `WORKERS=4` cho Joern và `INFERENCE_WORKERS=10` cho Vertex AI.

Graph index được đọc từng dòng; audit chỉ giữ ID/hash/đường dẫn. Embedding ghi qua NumPy memmap, cache đọc bằng mmap; decoder CodeT5 được giải phóng trước encoding, encoder được giải phóng trước projection/Joern. Joern chạy với heap tối đa 2 GB và graph LRU giữ tối đa hai mẫu. Một khóa ở shared cache chặn các stage từ notebook/batch khác chạy đồng thời; hãy dừng batch trước khi chạy notebook. Không giảm full train, full test cohort hay top-50 để tiết kiệm RAM.

CPG mới được lưu lossless tại `shared_cache/joern/<code_sha256>/target.bin.gz`; manifest giữ checksum file gzip và checksum bytes CPG gốc. Bản gzip được giải nén và đối chiếu hash trước khi publish. Scratch riêng của mẫu chỉ được xóa sau khi cả CPG và whole-graph feature đã được xác minh. Cache CPG raw cũ vẫn được chấp nhận; CPG nén được giải nén khi cần chạy Joern lại. Cách lưu này giảm dung lượng mà giữ nguyên graph, cohort và thuật toán.

Ngày 2026-10-13 batch nền đã được dừng để sửa lỗi RAM và nhường máy cho notebook; không tự chạy lại batch khi người dùng đang chạy notebook. Cache hoàn tất và manifest hợp lệ vẫn dùng lại; phần encoding chưa hoàn tất phải tính lại. File `runs/batch_status.json` ghi `KeyboardInterrupt` cho lần dừng này.

### Chạy GPU trên Kaggle

Notebook tự chứa: `kaggle_gpu_job/grace-kaggle-gpu.ipynb`. Bật GPU và Internet,
Run All. Tải đủ pinned Devign/ReVeal train/validation/test, encode CodeT5 GPU
và tạo projection đúng engine cho cả hai profile. Xem `kaggle_gpu_job/README.md`
để resume và import cache vào local. Notebook paper dùng cùng cache sau import.
