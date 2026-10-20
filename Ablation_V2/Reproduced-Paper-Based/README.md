> Active context run (v3): the local reproduction notebooks use the shared 24,000 UTF-8 byte prompt cap. This profile writes to `<dataset>/test_v3/`; previous `<dataset>/test/` artifacts remain historical.

# GRACE reproduced paper-based theo contract

Dùng `full-pipeline.ipynb`, `devign/full-pipeline.ipynb`, hoặc `reveal/full-pipeline.ipynb`. Profile này dùng CodeT5 thật → t-SNE → L2, Joern AST SimSBT và normalized Levenshtein, một demo train có nhãn và raw whole CPG.

Paper không cung cấp đủ tham số để tái lập bit-for-bit. Contract cũng thay model, split/cohort, template/caps và bắt buộc common top-50 trước semantic top-5. Chi tiết nguồn và các lựa chọn được ghi trong `../Reproduced-Code-Based/RESEARCH.md`; không dùng nhãn “đúng 100% paper”.

```bash
python reproduction_pipeline.py audit --dataset reveal --split test
python reproduction_pipeline.py prepare --dataset reveal --split validation --max-targets 2
python reproduction_pipeline.py prepare --dataset reveal --split test
python reproduction_pipeline.py freeze --dataset reveal --split test
python reproduction_pipeline.py infer --dataset reveal --split test --inference-workers 10
```

Engine, runtime và cache đã xác minh dùng chung với `../Reproduced-Code-Based`. Output và freeze riêng trong thư mục này. Đổi sang Devign bằng `--dataset devign`. Notebook hiện dùng full test, checkpoint CodeT5 đã tải, `RUN_PREPARE=True`, `FREEZE=True`, `RUN_INFERENCE=True`. `INFERENCE_WORKERS=10` gọi Vertex AI đồng thời, còn `WORKERS=4` giữ Joern chạy đồng thời tối đa 4 worker. Run All sẽ prepare, freeze rồi inference; kết quả được checkpoint từng request và xuất theo thứ tự target. CLI hỗ trợ `--inference-workers` (mặc định 10).

Pool candidate cũ bị lệch thì chạy `rebuild-full-retrievals` theo hướng dẫn trong README của Code-Based một lần trước khi prepare. Chế độ Joern shard (`--joern-shard-index`/`--joern-shard-count`) và merge archive cũng dùng engine chung ở Code-Based; mỗi profile cần một bộ archive riêng vì tập demo có thể khác.

Đọc t-SNE transductive policy trong tài liệu nghiên cứu trước khi diễn giải: fit trên train + code features không có nhãn của toàn bộ cohort; tọa độ của smoke không dùng cho full run. Chỉ so sánh sau khi target/train/candidate sample identities, contract và prompt policy đã được xác nhận cùng Full.

Xem `../Reproduced-Code-Based/VALIDATION.md` cho phạm vi kiểm tra thực tế. Revision `evaluation_contract_v2_graph40x80_20261013` dùng cap chung 40 node/80 edge, bao phủ cả 16 arm hiện có. Profile paper tự đọc cap mới khi prepare; không cần chạy lại Full chỉ vì cap 25/25 cũ. Manifest experiment lịch sử vẫn giữ hash cũ.

### Chạy GPU trên Kaggle

Dùng notebook tự chứa `../Reproduced-Code-Based/kaggle_gpu_job/grace-kaggle-gpu.ipynb`.
Bật GPU và Internet rồi Run All: tải đúng HF commit, hash Parquet/checkpoint,
encode đầy đủ Devign/ReVeal trên GPU và xuất cả cache projection code/paper.
Xem `../Reproduced-Code-Based/kaggle_gpu_job/README.md` để resume/import.
Hai profile dùng chung `Reproduced-Code-Based/shared_cache`, nên import một lần.
