# Kế hoạch khắc phục tuân thủ Delta-GRACE

Phạm vi: mã Delta-GRACE và các artifact mới. Không chạy lại hay thay đổi
implementation/kết quả V1–V2 lịch sử.

## Mục tiêu

1. Mọi giá trị đã quy định phải được resolve từ
   `STANDARD_FOR_ALL_INFERENCES/evaluation_contract.yaml`.
2. Nhãn target chỉ xuất hiện ở artifact sealed và evaluator.
3. Một run phải có thể audit lại từ target IDs, card/demo IDs, prompt, raw
   response, parser, metric, checkpoint fingerprint và cost/token usage.
4. Claim graph-grounded chỉ hợp lệ khi graph thực sự có nội dung đã render vào
   prompt.
5. Metric so sánh ghép cặp chỉ dùng cùng tập record ID; coverage và invalid
   response luôn được báo cáo.

## Các thay đổi

| Ưu tiên | Hạng mục | Tiêu chí nghiệm thu |
| --- | --- | --- |
| P0 | Evaluator | Resolve parser qua contract, fingerprint không mở thư mục, checkpoint resume an toàn. |
| P0 | Graph gate | Card export nhưng không trích được node/edge dùng được bị từ chối trước prompt. |
| P0 | Vertex runner | Resume theo fingerprint; raw response không mất khi gián đoạn; manifest có token/cost và ledger. |
| P1 | Đánh giá | Baseline bắt buộc cùng ID; bootstrap và McNemar cho comparison đã chọn; metric ghi rõ valid-only coverage. |
| P1 | Retrieval audit | Sinh mẫu review mù, báo cáo duplicate/leak và near-duplicate để con người chốt chính sách. |
| P1 | Legacy audit | Báo cáo số prediction thay đổi theo nhãn thật và phân bố parser/error. |
| P2 | Controls | Lưu specification cho graph/order/label controls; chỉ chạy khi có cohort và cấu hình đã chốt. |

## Điều không tự động suy diễn

- Không xem metric tốt hơn là cải tiến nếu MCC/balanced accuracy và khoảng tin
  cậy chưa xác nhận.
- Không thay đổi contract để chạy ablation graph-off. Những control đó phải
  được ghi rõ là ablation ngoài main contract.
- Audit retrieval tạo evidence cho duyệt thủ công, không tự khẳng định
  relevance của patch card.
