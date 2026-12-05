# Nhập output inference từ Kaggle

**Tiếng Việt** | [English](README_import_inference_output.en.md)

[README gốc](../../../README.md) · [Mã dùng chung](../README.md)

Importer này đặt các output đã tải về vào bên trong dự án, mỗi arm một thư mục riêng.

## Chạy sau mỗi lần inference trên Kaggle

Tải trọn thư mục output Kaggle (hoặc tệp ZIP của nó) sao cho có cả `records.jsonl` và `run_manifest.json`. Sau đó, từ thư mục gốc `Graduation-Project`, chạy một lệnh cho split vừa hoàn tất:

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B2 --split validation `
  --source "C:/path/to/downloaded/validation"
```

Sau khi ngưỡng validation đã khóa và output inference test đã tải về, chạy cùng lệnh với `--split test` và thư mục output test đó. Thay `B2` bằng arm mà README của arm đó nêu. Importer nhận cả thư mục tải về, một tệp ZIP, hoặc một tệp `records.jsonl` có thư mục cha theo cấu trúc Kaggle `seed_<n>/<dataset>/<split>/`.

Các đầu vào cố định, tính theo đường dẫn trong dự án:

- Metadata đầu vào frozen của Ext20: `GRACE/output/frozen_inputs/inputs.parquet` (giữ ở local, không có trong Git)
- [Runtime lock của inference](inference_runtime_lock.json)

## Nơi lưu output

Mỗi lần nhập được ghi vào:

```text
GRACE/runs/final/{dataset}/{split}/{arm}/{seed}/
```

Ví dụ, output validation Devign seed 42 của B2 được lưu trong `GRACE/runs/final/devign/validation/B2/42/`. Vì vậy dataset, split, arm và seed có thư mục riêng biệt. Mọi đường dẫn đều nằm trong `Graduation-Project`.

Mỗi nhóm đã nhập gồm:

- `records.jsonl`: records đã chuẩn hóa cho các bước sau.
- `source_records.jsonl`: nguyên vẹn các byte gốc từ Kaggle.
- `run_manifest.json`: manifest đã chuẩn hóa và hash của output.
- `source_run_manifest.json`: nguyên vẹn manifest của Kaggle.
- `import_manifest.json`: nguồn, hash metadata frozen (với validation) và provenance của lần nhập.

Records validation được ghép theo ID với `label` và `group` đã freeze trong `inputs.parquet`. Records test được chép mà không phân tích hay ghép nhãn, importer chỉ kiểm ID test bằng các cột `split`, `dataset` và `id`. Trước khi ghi bất kỳ thứ gì, importer còn kiểm tra danh tính và hash của manifest Kaggle, số dòng kỳ vọng, độ phủ ID, SHA của model trong runtime và giá trị điểm. Một lô được kiểm tra trọn vẹn trước khi nhập bất kỳ nhóm nào.

Output khác với output đã có không bị ghi đè, trừ khi thêm `--replace`. Khi thay thế, importer giữ trước một bản sao trong `superseded_imports/`. Nhập lại cùng một nguồn không làm thay đổi kết quả.

`GRACE/runs/final/` nằm trong `.gitignore` vì records inference có dung lượng lớn. Records đã nhập vẫn nằm trên máy, trong `Graduation-Project`, sẵn sàng làm đầu vào cho Ext20. Lượt chạy Ext20 đã đóng gói hiện có thêm `scores.parquet`. Việc nhập output Kaggle mới không tự dựng lại tệp parquet đó và không tự chuyển hướng script phân tích đang có. Mọi phân tích Ext20 đang đọc tệp parquet đã đóng gói phải được trỏ rõ tới các records vừa nhập (hoặc dựng lại bảng điểm) trước khi báo cáo kết quả từ chúng.
