# B3-nodiff

**Tiếng Việt** | [English](README.en.md)

[README gốc](../../../README.md) · [Danh sách arm GRACE](../../README.md)

Dùng specs theo split và đúng một cặp TRAIN đã duyệt cho mỗi dataset. Giữ cặp giữa validation và test, bỏ Key difference.

Chạy các lệnh từ thư mục gốc của repo. Cài Kaggle CLI bằng `python -m pip install kaggle` và đăng nhập. Dùng Notebook Output hoặc Kaggle Dataset có file model `Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf`. Notebook kiểm SHA-256 của model trước khi nạp.

## 1. Dựng bundle validation

Mở [01_build_bundles.ipynb](notebooks/01_build_bundles.ipynb) trên máy local với môi trường Python của dự án. Điền `KAGGLE_OWNER`, để `SPLIT = 'validation'` rồi chạy các cell. `MODEL_KERNEL` mặc định trỏ tới Notebook Output trong README gốc. Nếu dùng Kaggle Dataset chứa model, điền `MODEL_DATASET` và đặt `MODEL_KERNEL = None`. Freeze mặc định ở `GRACE/output/research_freeze_20261101`. Với arm phụ thuộc B2, trước hết chạy notebook B2 để tạo cache trong `GRACE/output/b2_frozen_donor/<dataset>/<split>` trực tiếp từ donor bank đã freeze. Đặt specs dạng `<dataset>_<split>_15arms.jsonl` trong `GRACE/data/specs` và pool `eligible_pairs.<dataset>.jsonl` trong `GRACE/data/b3_pairs/<arm>/<split>`.

Nếu có raw prompt đã freeze, điền `PROMPT_FILES` cho đủ các cặp `(seed, dataset)` của split. Giá trị là đường dẫn JSONL hoặc `outer.zip!inner.zip!prompts.jsonl`. Mỗi dòng cần `id`, `prompt` và `prompt_sha256`. Notebook so toàn bộ ID với freeze và hash tập prompt với records lịch sử nếu nhóm đã từng chạy. Nếu lệch, lấy đúng prompt hoặc dữ liệu nguồn đã freeze rồi dựng lại.

Có thể đặt input lịch sử dưới `GRACE/data/historical_inputs` theo [bảng vị trí artifact](../../shared/kaggle_workflow/historical_prompt_sources.json) rồi điền `ARCHIVE_ROOT` để chọn input theo arm, split, dataset và seed. Chỉ chọn cách này nếu bảng có đủ các nhóm của split. Với split dựng từ code, để `ARCHIVE_ROOT = None`.

Notebook tạo thư mục `dataset` chứa ZIP và metadata, cùng thư mục `kernel` chứa notebook đã điền hash bundle. ZIP chứa raw prompt, manifest, runtime lock và scripts Kaggle. Nhãn đích giữ ở local.

## 2. Chạy validation trên Kaggle

Push bản stage của [02_validation.ipynb](notebooks/02_validation.ipynb) trong `validation/kernel`. Thay `<owner>` bằng username ở bước 1.

```powershell
kaggle datasets create -p "GRACE/output/kaggle/B3-nodiff/validation/dataset"
kaggle datasets status "<owner>/grace-b3-nodiff-validation-inputs"
kaggle kernels push -p "GRACE/output/kaggle/B3-nodiff/validation/kernel" --accelerator NvidiaTeslaT4
kaggle kernels status "<owner>/grace-b3-nodiff-validation"
kaggle kernels output "<owner>/grace-b3-nodiff-validation" -p "GRACE/output/kaggle/B3-nodiff/validation"
```

Nếu dataset đã tồn tại, dùng `kaggle datasets version -p "GRACE/output/kaggle/B3-nodiff/validation/dataset" -m "Refresh validation bundle"`. Chờ dataset sẵn sàng rồi push kernel. Tải output khi kernel hoàn tất. Kết quả cần có `validation/output/status.json` với `state=complete` và `output/seed_<seed>/<dataset>/validation/records.jsonl` kèm `run_manifest.json`.

## 3. Khóa ngưỡng local

```powershell
python "GRACE/B3s/B3-nodiff/notebooks/03_lock_thresholds.py"
```

Script chọn ngưỡng tối đa hóa MCC trên validation, từ 0.01 đến 0.99 bước 0.01. Khi MCC hòa trong 1e-9, chọn ngưỡng gần 0.50 nhất, rồi chọn ngưỡng nhỏ hơn nếu vẫn hòa.

Script kiểm tra census và SHA-256 của output validation. Giá trị mới chỉ được thêm nếu key `dataset|arm|seed` còn thiếu. Nếu đã có và trùng, script giữ nguyên `GRACE/thresholds.json` và cấp receipt để dựng test. Nếu khác, script in cả hai giá trị, thoát với mã lỗi và giữ nguyên file khóa. Kiểm tra lại arm, seed, prompt bundle, runtime và output validation trước khi chạy lại. Dựng test sau khi khóa thành công.

## 4. Chạy test trên Kaggle

Mở lại notebook bước 1, đổi sang `SPLIT = 'test'` và chạy các cell. Cập nhật `PROMPT_FILES` nếu dùng prompt có sẵn. Bundle test mang theo ngưỡng trong receipt của bước 3.

```powershell
kaggle datasets create -p "GRACE/output/kaggle/B3-nodiff/test/dataset"
kaggle datasets status "<owner>/grace-b3-nodiff-test-inputs"
kaggle kernels push -p "GRACE/output/kaggle/B3-nodiff/test/kernel" --accelerator NvidiaTeslaT4
kaggle kernels status "<owner>/grace-b3-nodiff-test"
kaggle kernels output "<owner>/grace-b3-nodiff-test" -p "GRACE/output/kaggle/B3-nodiff/test"
```

Nếu dataset đã tồn tại, dùng `kaggle datasets version -p "GRACE/output/kaggle/B3-nodiff/test/dataset" -m "Refresh test bundle"`. Push bản stage của [04_test.ipynb](notebooks/04_test.ipynb) trong `test/kernel`. Test dùng `s >= tau` để ghi `pred_locked` và xuất `output/seed_<seed>/<dataset>/test/records.jsonl` kèm manifest. Đọc `test/output/status.json` để xác nhận đủ census. Ghép nhãn test đã freeze theo ID ở local để tính metric.

Nếu `status.json` ghi `timed_out`, lấy ZIP checkpoint từ output. Tạo dataset riêng tư chứa ZIP bằng `kaggle datasets init -p <checkpoint-dir>`, điền metadata, rồi chạy `kaggle datasets create -p <checkpoint-dir>`. Thêm ID dataset checkpoint vào `dataset_sources` trong `kernel-metadata.json` đã stage và push lại kernel. Checkpoint chỉ nối tiếp cùng bundle và split.

## 5. Nhập output vào cây dữ liệu Ext20

Sau khi tải output Kaggle xong, chạy importer một lần cho từng split. Script tự tìm các nhóm dataset/seed trong thư mục tải về, xác minh manifest, census, ID, model SHA và log-probability, rồi đặt file vào `GRACE/runs/final/{dataset}/{split}/B3-nodiff/{seed}/`.

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B3-nodiff --split validation `
  --source "GRACE/output/kaggle/B3-nodiff/validation"
```

Sau bước khóa ngưỡng, tải output test rồi chạy:

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B3-nodiff --split test `
  --source "GRACE/output/kaggle/B3-nodiff/test"
```

Mỗi nhóm output gồm `records.jsonl` đã chuẩn hóa cho Ext20, `source_records.jsonl` nguyên bản tải từ Kaggle, manifest nguồn và manifest nhập. Với validation, importer ghép `label` và `group` từ `GRACE/output/frozen_inputs/inputs.parquet` theo ID. Với test, importer chỉ đọc ID và điểm; không đọc nhãn test. Nếu cùng arm/dataset/split/seed đã có output khác, importer dừng thay vì ghi đè; chỉ dùng `--replace` khi muốn lưu bản hiện tại vào `superseded_imports/` trước khi thay. Chi tiết: [tài liệu importer](../../shared/kaggle_workflow/README_import_inference_output.md).

Xem [cách đối chiếu output theo ID với records tham chiếu](../../shared/README.md#chạy).

[Kaggle CLI datasets](https://github.com/Kaggle/kaggle-cli/blob/main/docs/datasets.md) · [Kaggle CLI kernels](https://github.com/Kaggle/kaggle-cli/blob/main/docs/kernels.md)
