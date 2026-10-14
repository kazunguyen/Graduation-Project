# Khôi phục các lần chạy Kaggle vừa tải về

Traceback và log gốc được giữ trong `diagnostics/downloaded_runs/`; các manifest in trong log được trích vào `diagnostics/downloaded_run_recovery_report.json`.

| Notebook | Log cho thấy |
| --- | --- |
| Devign all-off | BGE và CodeT5 đã hoàn thành chuẩn bị; lỗi ở bước in MCC vì `evaluation=None`. |
| ReVeal all-on | BGE và CodeT5 đã hoàn thành chuẩn bị; lỗi ở bước in MCC vì `evaluation=None`. |
| ReVeal all-off | BGE và CodeT5 đã hoàn thành chuẩn bị; lỗi ở bước in MCC vì `evaluation=None`. |
| Devign all-on | BGE đã hoàn thành retrieval 2732/2732 và đi qua tạo prompt, rồi pipeline cũ đọc `targets` sau khi giải phóng biến. Chưa bắt đầu CodeT5. |

Nếu session của ba notebook chỉ lỗi in kết quả còn sống, chép `show_prepared_results.py` vào một cell mới và chạy. Nó chỉ đọc kết quả đã có và không chạy lại pipeline.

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
