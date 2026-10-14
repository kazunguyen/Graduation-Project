# Khôi phục các lần chạy Kaggle vừa tải về

Output đầy đủ của bốn lần chạy đã được tải vào `kaggle_outputs/`. Mỗi notebook có hai arm encoder đã hoàn thành retrieval và prompt: Devign 2.732 target/encoder, ReVeal 2.274 target/encoder. Xem [kaggle_outputs/README.md](kaggle_outputs/README.md) và `kaggle_outputs/validation_report.json`.

| Notebook | Output đã tải |
| --- | --- |
| Devign all-off | BGE và CodeT5 hoàn thành chuẩn bị. |
| ReVeal all-on | BGE và CodeT5 hoàn thành chuẩn bị. |
| ReVeal all-off | BGE và CodeT5 hoàn thành chuẩn bị; lấy bản v4 vì v5 bị hủy và không có output. |
| Devign all-on | BGE và CodeT5 hoàn thành chuẩn bị; output còn giữ cache CodeT5. |

Traceback và log notebook lỗi trước khi sửa vẫn được giữ trong `diagnostics/downloaded_runs/`; `diagnostics/downloaded_run_recovery_report.json` là báo cáo lịch sử của các notebook lỗi đó. Các script sửa phiên và in kết quả dùng một lần đã được dọn sau khi tải đủ output.

Để chạy tiếp bằng notebook đã sửa:

1. Giữ Dataset artifact bundle làm Input như cũ.
2. Nếu dùng session mới, chọn **Input > Add Input > Notebook Output Files** và gắn Output của lần chạy cũ. Giữ nguyên cấu trúc thư mục output.
3. Chạy notebook cập nhật. Runner tự tìm thư mục `Graduation-Project/Ablation_V3` trong các Input, đối chiếu đầy đủ ID/hash/schema retrieval và prompt với target của arm hiện tại. Arm đã chuẩn bị hoàn chỉnh được dùng lại trước bước tải train/model. Các cache embedding/ranking còn lại được chép vào workspace và kiểm tra theo manifest trước khi tái sử dụng.

Kaggle hỗ trợ dùng output của notebook trước làm Input: https://www.kaggle.com/docs/notebooks . Việc khôi phục chỉ thực hiện được nếu Output thực tế vẫn còn; tải riêng file `.ipynb` chỉ giữ log/đường dẫn, không giữ các file `.npy` hoặc JSONL retrieval/prompt được ghi ra ngoài notebook. Nếu không còn session và không có Output đã lưu thì phải tính lại phần artifact bị mất.

Workspace cần giữ trong Output:

```text
/kaggle/working/ablation_v3_bundle/workspace/Graduation-Project/Ablation_V3/
  shared_cache/
  Devign/outputs/{all_on,all_off}/{bge_code_v1,codet5_base}/test/
  Reveal/outputs/{all_on,all_off}/{bge_code_v1,codet5_base}/test/
```

`evaluation=None` là trạng thái đúng khi inference tắt; không có MCC/balanced accuracy ở bước chuẩn bị. Notebook mới xử lý trạng thái này và mặc định không gọi inference.
