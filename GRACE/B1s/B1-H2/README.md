# Output inference của B1-H2

**Tiếng Việt** | [English](README.en.md)

[README gốc](../../../README.md) · [Danh sách arm GRACE](../../README.md)

> Ghi chú chỉ nhập: bộ sinh inference GRACE dùng chung hiện tại cố ý không gồm B1-H2. README này ghi nơi đặt một output Kaggle có sẵn của B1-H2 cho Ext20, và không khẳng định dự án này chạy lại được arm đó.

## Nhập output validation

Chạy từ thư mục gốc Graduation-Project sau khi tải output Kaggle:

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B1-H2 --split validation `
  --source "GRACE/output/kaggle/B1-H2/validation"
```

Nhãn và nhóm của validation được ghép ở local theo ID từ tệp parquet metadata của Ext20.

## Nhập output test

```powershell
python GRACE/shared/kaggle_workflow/import_inference_output.py `
  --arm B1-H2 --split test `
  --source "GRACE/output/kaggle/B1-H2/test"
```

Importer kiểm tra ID của test mà không đọc nhãn test.

## Nơi lưu

Với mỗi dataset và seed tìm thấy, output được lưu trong dự án tại:

`GRACE/runs/final/{dataset}/{split}/B1-H2/{seed}/`

Thư mục gồm `records.jsonl` sẵn dùng cho Ext20, các dòng gốc đã tải về trong `source_records.jsonl`, manifest nguồn và manifest nhập. Output khác không thể ghi đè lần nhập đã có, trừ khi thêm `--replace`. Tùy chọn này sao lưu lần nhập cũ vào `superseded_imports/`.

Xem [tài liệu importer dùng chung](../../shared/kaggle_workflow/README_import_inference_output.md).
