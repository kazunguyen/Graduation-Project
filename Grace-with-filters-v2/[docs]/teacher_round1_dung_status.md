# Đợt 1 — đối soát nền thực nghiệm của Dũng

Ngày chạy audit: 07/10/2026. Phạm vi là artifact của
`../GRACE-with-filters` và Delta-GRACE mới; không gọi LLM, không thay đổi bất
kỳ prediction/response lịch sử nào.

## Trạng thái theo yêu cầu của thầy

| Yêu cầu | Trạng thái | Bằng chứng / giới hạn |
| --- | --- | --- |
| Parser đúng, không ép lỗi thành 0/1 | Hoàn thành cho run mới | Contract parser chỉ nhận `0` hoặc `1` ở dòng cuối. Các response rỗng/malformed là `invalid`. |
| Re-parse response cũ | Hoàn thành trong phần có raw response | Devign staged: 26.554/27.153 response có final verdict legacy rõ ràng; Reveal external: 2.225/2.238. CSV V1/V2 không có raw response hoặc ID nên không re-parse/pair được. |
| Một evaluator chung | Hoàn thành | `06_evaluation` trả confusion matrix, Accuracy, Precision, Recall, F1, MCC, balanced accuracy, positive rate, coverage/invalid rate, hai baseline tầm thường và paired bootstrap nếu có baseline cùng ID. |
| Bảng quản lý run | Hoàn thành cho run mới; historical là một phần | Template nằm ở `run_ledger_template.csv`; audit sinh `dung_legacy_run_ledger.csv`, ghi rõ trường nào không còn truy xuất được. |
| Nhãn target không vào retrieval/prompt | Hoàn thành cho run mới | Stage `00_target_manifest` tách `targets.jsonl` không nhãn khỏi `sealed_labels.jsonl`; smoke test xác nhận retrieval/prompt không chứa `label`/`sealed_label`. |
| Kiểm tra graph thực tế | Phát hiện blocker ở Devign staged | 27.153/27.153 graph verbalization là `(No graph information available)`. Không dùng artifact đó để tuyên bố lợi ích graph. |
| Kiểm tra retrieval thực tế | Phát hiện confound | Mọi query cũ đều nhận 2 vulnerable + 2 non-vulnerable demo. Top-10 demo chiếm 25,62% slot Devign và 70,27% slot Reveal external. |
| Tách target subset và retrieval pool | Hoàn thành cho run mới | `--max-targets` chỉ giới hạn target manifest; index patch luôn dùng toàn bộ Big-Vul train theo contract. |
| Graph export fail-closed | Hoàn thành và smoke-tested | Runner buộc `joern-parse -> joern-export`, ghi command/stderr/return code từng side; smoke test một patch tạo 11/12 PDG `.dot` files. |

## Kết quả audit cần giữ nguyên khi viết báo cáo

- CSV V1/V2 chỉ là **archival metrics**. Không có record ID nên không thể làm
  paired bootstrap, McNemar, đối chiếu prediction theo sample hay mở prompt.
- Parser compatibility của staged raw response khớp prediction lưu sẵn gần như
  hoàn toàn, nhưng đây là parser legacy `Vulnerable/Non-vulnerable`; không được
  dùng thay strict parser `0/1` của run mới.
- Raw-response Devign staged có MCC xấp xỉ `0,04`, trong khi baseline luôn
  vulnerable có F1 xấp xỉ `0,63`. Đây là lý do không diễn giải F1 đơn lẻ.
- Graph của external Reveal có coverage 1,0, nhưng không làm mất kết luận về
  Devign staged: hai run khác nhau, artifact và điều kiện cũng khác nhau.

## Điều kiện trước Đợt 2

1. Chọn và đăng ký trước một target development split, model, token budget,
   candidate pool và prompt hash.
2. Export Joern cho kho patch card đã chọn; chỉ card `joern_exported` mới vào
   prompt.
3. Chấm mù card retrieval trên 50 Devign + 50 Reveal, kèm random-card control.
4. Chạy đúng một ablation: cùng candidate pool/cùng demo/cùng prompt, chỉ đổi
   biểu diễn raw patch pair thành patch-evidence card.
5. Chỉ sang test khi chênh lệch MCC/balanced accuracy trên development có CI
   ghép cặp 95% không chứa 0; nếu không, báo cáo failure mode thay vì thêm
   component mới.
