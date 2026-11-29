# GRACE shared pipeline

Thư mục này chứa mã dùng chung cho 14 arm GRACE đã đóng gói (không gồm B1H2). Các module Python lõi vẫn nằm trực tiếp ở `shared/` vì chúng import lẫn nhau bằng tên phẳng; giữ nguyên vị trí và nội dung cũng bảo toàn hash của các nguồn B2 đã xác minh.

## Cấu trúc

- `download_contract_data.py`, `evaluation_contract.yaml`: tải và chuẩn hóa dataset theo contract đã pin.
- `prepare_joern_cpg.py`, `graph_extractor.py`: trích xuất và biểu diễn CPG. `prepare_joern_cpg.py` giữ nguyên hash nguồn ghi trong B2 manifest.
- `embedding_engine.py`, `prepare_embedding_cache.py`: encoder và builder cache CodeT5 tổng quát.
- `config.py`, `data_loader.py`, `prompt_builder.py`, `prompt_template.txt`, `retrieval_engine.py`: cấu hình, đọc dữ liệu, tạo prompt và truy hồi demo.
- `parser.py`, `evaluator.py`: đọc câu trả lời và tính metric.
- `export_diagnostic_specs.py`, `prepare_kaggle_bundle.py`: đóng gói prompt/spec cho luồng Kaggle.
- `diagnostic_kit/src/grace_diag/`: probes và quản lý token budget được dùng khi dựng prompt.
- `diagnostic_kit/scripts/run_matrix.py`, `configs/arms.yaml`, `configs/protocol.yaml`: renderer chung. `--dry-run` chỉ xuất raw prompt, không gọi LLM.
- `diagnostic_kit/scripts/build_specs_15arms.py`, `contrastive_pair_builder.py`, `sink_evidence.py`, `amended_b3.py`: chuẩn hóa specs nhiều arm và dựng evidence/demo B3.
- `tier1_prompt_tools/prepare_cached.py`: helper notebook chuẩn bị prompt B1/B2.
- `embeddings/`: helper Kaggle riêng cho Devign validation/test; đã đối chiếu hash với source package.
- `bundle_tools/`: ghép các phần ZIP từ Drive và xác minh SHA-256.
- `environment/`: đầu vào dependencies và lockfile cho Linux x86_64, Python 3.11. Cài từ repo root bằng `python -m pip install -r GRACE/shared/environment/requirements.txt`.
- `evidence/PROMPT_VERIFICATION.json`: đối chiếu prompt B2 với donor bank đã chốt.
- `manifests/SHARED_FILES_MANIFEST.json`: bản chụp manifest của gói nguồn ban đầu; danh sách file trong đó phản ánh cấu trúc lúc đóng gói, gồm cả các bản sao đã được dọn khỏi working tree.

## Chạy

Hướng dẫn pipeline từng bước và các lệnh tái tạo nằm trong [README ở repo root](../../README.md). Chạy lệnh từ repo root. Các module Python flat-import cần `GRACE/shared` trên `PYTHONPATH` khi được gọi từ một thư mục khác. Joern chạy trên Linux/WSL; xem hướng dẫn gốc để biết đường dẫn local của tool.

Mỗi arm có quy trình đóng gói, validation, khóa ngưỡng và test trong README của arm. [kaggle_workflow/](kaggle_workflow/) dùng chung bộ đóng gói, worker Kaggle và script khóa ngưỡng. [thresholds.json](../thresholds.json) lưu ngưỡng theo dataset, arm và seed. [historical_prompt_sets.json](kaggle_workflow/historical_prompt_sets.json) lưu hash tập prompt để kiểm đúng đầu vào theo records lịch sử.

Sau khi tải output Kaggle về, có thể đối chiếu score và logprob theo từng ID. Đặt records tham chiếu dưới `GRACE/data/historical_records/` với cấu trúc đường dẫn `source` trong manifest lịch sử, rồi chạy từ repo root:

```powershell
python GRACE/shared/kaggle_workflow/compare_output.py --arm B2 --split test --reference-root GRACE/data/historical_records
```

Script kiểm tra đủ ID, hash prompt, score, logprob, raw token và dự đoán theo ngưỡng hiện hành. Chọn `--split validation` để đối chiếu validation.

Xem [kết quả kiểm tra quy trình và phạm vi đối chiếu](kaggle_workflow/VERIFICATION.md).

Để khảo sát raw prompt từ specs, chuẩn bị split và tokenizer đã pin rồi chạy từ repo root:

```powershell
python GRACE/shared/diagnostic_kit/scripts/run_matrix.py `
  --dataset devign --split validation `
  --specs GRACE/data/specs/devign_validation_15arms.jsonl `
  --arms B2 --tokenizer YOUR_PINNED_TOKENIZER_PATH `
  --dry-run --out GRACE/runs/prompts/B2/devign_validation
```

Thay `B2` bằng arm cần khảo sát. Với `B2-rand` và `B1-shuf`, truyền thêm donor có dữ liệu tương ứng với renderer. Để tái tạo run, dùng notebook bước 1 của arm để áp dụng quy tắc dựng prompt riêng và so khớp hash trước khi đóng ZIP.

## Dọn dẹp đã làm

Đã xóa `__pycache__`, hướng dẫn `RUN_GUIDE.md` trỏ tới runner/test không có trong gói này, cùng bốn bản sao byte-identical của `embedding_engine.py`, `prepare_embedding_cache.py`, `prepare_joern_cpg.py` và `graph_extractor.py`. Các nguồn canonical và helper còn dùng được vẫn được giữ.
