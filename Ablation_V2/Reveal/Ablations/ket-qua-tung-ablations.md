> Tài liệu/kết quả lịch sử của implementation cũ. Notebook hiện chạy code-based v2; xem [README.md](README.md) cho định nghĩa hiện tại. Các metric dưới đây không phải kết quả v2.

# Kết quả các ablation — ReVeal

Full cải tiến C1–C8 đã chạy xong trên test cố định. Đây là repeat evaluation trên
cùng cohort 2.274 mẫu từng được dùng trong V5; không xem là đánh giá trên test
chưa từng quan sát.

| Arm | Test n | Commit chứa run | Accuracy | Balanced accuracy | Precision | Recall | F1 | MCC | Invalid rate | Trạng thái |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| Full cải tiến (C1–C8) | 2.274 | ghi trong commit sau khi commit run | 0.7880 | 0.5541 | 0.1613 | 0.2609 | 0.1993 | 0.0882 | 0.0000 | Hoàn tất; 2.274/2.274 response hợp lệ |

Kết quả được ghi ở `Full-cai-tien/test/evaluation/evaluation.json` và
`Full-cai-tien/test/full_cai_tien_manifest.json`. Confusion matrix: TN=1.732,
FP=312, FN=170, TP=60. Đồ thị có 2.045/2.274 mẫu (89,93%) với GraphVerb thực;
229 mẫu fallback vì Joern không xuất graph khả dụng. CPG/GraphVerb không khả
dụng không bị loại khỏi cohort dự đoán. Graph slicing là heuristic reverse
reachable sink slice, không phải semantic DDG/CDG.

## Lịch sử ngoài Ablation_V2

V5 đã chạy ReVeal test trên 2,274 mẫu. Kết quả lịch sử ghi 604 response hợp lệ, 1,670 invalid (73.44% invalid); metrics tính trên 604 response hợp lệ. Đây không phải kết quả của Full cải tiến C1–C8 trong thư mục này và không được trộn vào bảng ablation mới.
# Kết quả các ablation — Reveal

Chưa có lần chạy nào được xác nhận là **Full C1–C8 tuân thủ Reveal ablation
contract**. V5 (`v5_reveal_test_full`) đã chạy trên cùng 2,274 test target,
nhưng là baseline/version run, không phải Full C1–C8; lần đó có 604 response
hợp lệ và 1,670 invalid. Graph JSONL có 2,274 dòng nhưng parser ghi rỗng node
cho cả cohort, nên không đủ điều kiện claim GraphVerb/CPG.

Các notebook mới đã được chuẩn bị nhưng chưa chạy inference:

- Full: `Full-cai-tien/full_cai_tien_reveal.ipynb`
- Tái parse CPG + tạo GraphVerb: `../trich-xuat-lai-cpg-and-graphverb.ipynb`

Khi chạy xong, bổ sung commit, manifest, contract audit, graph coverage,
invalid rate, confusion matrix, MCC và balanced accuracy tại đây. Nhắc lại:
đây là repeat evaluation vì frozen test đã được dùng ở V5.
