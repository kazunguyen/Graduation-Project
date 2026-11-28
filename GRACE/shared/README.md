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
- `embeddings/`: helper Kaggle riêng cho Devign validation/test; đã đối chiếu hash với source package.
- `bundle_tools/`: ghép các phần ZIP từ Drive và xác minh SHA-256.
- `environment/`: đầu vào dependencies và lockfile cho Linux x86_64, Python 3.11. Cài từ repo root bằng `python -m pip install -r GRACE/shared/environment/requirements.txt`.
- `evidence/PROMPT_VERIFICATION.json`: đối chiếu prompt B2 với donor bank đã chốt.
- `manifests/SHARED_FILES_MANIFEST.json`: bản chụp manifest của gói nguồn ban đầu; danh sách file trong đó phản ánh cấu trúc lúc đóng gói, gồm cả các bản sao đã được dọn khỏi working tree.

## Chạy

Hướng dẫn pipeline từng bước và các lệnh tái tạo nằm trong [README ở repo root](../../README.md). Chạy lệnh từ repo root. Các module Python flat-import cần `GRACE/shared` trên `PYTHONPATH` khi được gọi từ một thư mục khác. Joern chạy trên Linux/WSL; xem hướng dẫn gốc để biết đường dẫn local của tool.

## Dọn dẹp đã làm

Đã xóa `__pycache__`, hướng dẫn `RUN_GUIDE.md` trỏ tới runner/test không có trong gói này, cùng bốn bản sao byte-identical của `embedding_engine.py`, `prepare_embedding_cache.py`, `prepare_joern_cpg.py` và `graph_extractor.py`. Các nguồn canonical và helper còn dùng được vẫn được giữ.
