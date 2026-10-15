> Tài liệu/kết quả lịch sử của implementation cũ. Notebook hiện chạy code-based v2; xem [README.md](README.md) cho định nghĩa hiện tại. Các metric dưới đây không phải kết quả v2.

# Kết quả các ablation — Devign

Tài liệu này chỉ ghi các kết quả đã chạy trên tập test Devign cố định. Mỗi hàng phải tham chiếu tới commit chứa notebook, code, input và output tương ứng.

| Arm | Tập đánh giá | Commit tái lập | Accuracy | Balanced accuracy | Precision | Recall | F1 | MCC | Invalid rate | Ghi chú |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---|
| Full cải tiến (C1–C8) | 2,732 test mẫu | `fb0d4dc8cb0b0b0398fb2a5e11449aaff392787d` | 53.48% | 51.45% | 48.83% | 26.53% | 34.38% | 0.03345 | 0.00% | Pipeline hoàn tất; TN/FP/FN/TP = 1128/349/922/333. |

## Full cải tiến (C1–C8)

- Commit artifact: `fb0d4dc8cb0b0b0398fb2a5e11449aaff392787d` — `Add reproducible Devign full-improvement test run`.
- Notebook: `Ablation_V2/Devign/Ablations/Full-cai-tien/full_cai_tien_devign.ipynb`.
- Commit chứa code pipeline, Contract, frozen test targets/labels, GraphVerb, artifact GEPA, retrieval/prompt/inference/evaluation outputs và manifest chạy. CPG `graphs.jsonl` được giữ local và ignore vì vượt 100 MB; provenance/hash của nó nằm trong reextraction manifest.
- Có 2,612/2,732 mẫu (95.61%) có CPG Joern và GraphVerb thực; 120 snippet có PDG rỗng của Joern dùng GraphVerb fallback. Claim về graph chỉ áp dụng cho 2,612 mẫu graph-available; toàn bộ 2,732 mẫu vẫn được dự đoán và đánh giá.
- CPG slice là `reverse_reachable_sink_slice_v2`, một heuristic traversal; không diễn giải nó là semantic DDG/CDG backward slice.

Nguồn metrics: `Ablation_V2/Devign/Ablations/Full-cai-tien/test/evaluation/evaluation.json` trong commit artifact ở trên.
