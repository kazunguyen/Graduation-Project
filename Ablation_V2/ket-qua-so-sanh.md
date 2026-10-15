# So sánh kết quả ablation — Ablation V2 (lần implement cũ)

**Phạm vi:** đây là kết quả lịch sử của pipeline `Full-cai-tien` và các runner No-C trước khi chuyển sang nền `Reproduced-Code-Based`. Retrieval của lần chạy này dùng code/call/guard Jaccard, không dùng CodeT5. Các số liệu này không đại diện cho ablation code-based `_v2`; giữ nguyên để đối chiếu.

Đã rà ngày 2026-10-15: đối chiếu metric, confusion matrix và ID/nhãn của các prediction giữa các arm. Trạng thái lấy từ `test/*manifest.json`; metric lấy từ `test/evaluation/evaluation.json`. Các hàng trong cùng dataset dùng chung tập test. Không so sánh trực tiếp Accuracy giữa Devign và Reveal do phân bố nhãn khác nhau. `Δ MCC` = MCC của arm trừ MCC của Full trên cùng dataset.

## Devign

| Arm | Trạng thái | N test | Accuracy | Balanced Acc. | Precision | Recall | F1 | MCC | Δ MCC vs Full | Invalid |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Full cải tiến (C1–C8) | complete | 2732 | 53.48% | 51.45% | 48.83% | 26.53% | 34.38% | 0.0334 | 0.0000 | 0.00% |
| Bỏ C1 — Hybrid retrieval | complete | 2732 | 54.21% | 52.21% | 50.29% | 27.57% | 35.62% | 0.0507 | +0.0172 | 0.00% |
| Bỏ C2 — Stratified demo selection | complete | 2732 | 55.16% | 52.94% | 52.45% | 25.58% | 34.39% | 0.0702 | +0.0368 | 0.00% |
| Bỏ C3 — GEPA prompt | complete | 2732 | 54.87% | 53.09% | 51.44% | 31.24% | 38.87% | 0.0687 | +0.0353 | 0.00% |
| Bỏ C5 — Graph verbalization | complete | 2732 | 54.98% | 53.16% | 51.67% | 30.76% | 38.56% | 0.0706 | +0.0372 | 0.00% |
| Bỏ C6 — Graph slicing | complete | 2732 | 54.32% | 52.32% | 50.51% | 27.73% | 35.80% | 0.0533 | +0.0198 | 0.00% |
| Bỏ C7 — Security CoT | complete | 2732 | 53.84% | 51.89% | 49.57% | 27.81% | 35.63% | 0.0430 | +0.0095 | 0.00% |
| Bỏ C8 — MMR demo selection | complete | 2732 | 55.12% | 53.07% | 52.17% | 27.73% | 36.21% | 0.0711 | +0.0377 | 0.00% |

## Reveal

| Arm | Trạng thái | N test | Accuracy | Balanced Acc. | Precision | Recall | F1 | MCC | Δ MCC vs Full | Invalid |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Full cải tiến (C1–C8) | prepared_before_inference* | 2274 | 78.80% | 55.41% | 16.13% | 26.09% | 19.93% | 0.0882 | 0.0000 | 0.00% |
| Bỏ C1 — Hybrid retrieval | complete | 2274 | 78.32% | 55.34% | 15.84% | 26.52% | 19.84% | 0.0858 | -0.0024 | 0.00% |
| Bỏ C2 — Stratified demo selection | complete | 2274 | 82.81% | 57.25% | 20.94% | 25.22% | 22.88% | 0.1337 | +0.0455 | 0.00% |
| Bỏ C3 — GEPA prompt | complete | 2274 | 82.59% | 54.43% | 17.32% | 19.13% | 18.18% | 0.0848 | -0.0034 | 0.00% |
| Bỏ C5 — Graph verbalization | complete | 2274 | 76.78% | 62.78% | 20.55% | 45.22% | 28.26% | 0.1852 | +0.0970 | 0.00% |
| Bỏ C6 — Graph slicing | complete | 2274 | 79.38% | 55.15% | 16.15% | 24.78% | 19.55% | 0.0858 | -0.0024 | 0.00% |
| Bỏ C7 — Security CoT | complete | 2274 | 76.78% | 54.48% | 14.52% | 26.52% | 18.77% | 0.0696 | -0.0186 | 0.00% |
| Bỏ C8 — MMR demo selection | complete | 2274 | 77.88% | 55.48% | 15.79% | 27.39% | 20.03% | 0.0868 | -0.0014 | 0.00% |

## Nhận xét nhanh

- **Devign:** cả 7 ablation hoàn tất trên 2,732 mẫu. Bỏ C3 có F1 cao nhất (38.87%, Full 34.38%); bỏ C8 có MCC cao nhất (0.0711, Full 0.0334).
- **Reveal:** cả 7 ablation hoàn tất trên 2,274 mẫu. Bỏ C5 có Balanced Accuracy (62.78%), F1 (28.26%) và MCC (0.1852) cao nhất; Full lần lượt 55.41%, 19.93% và 0.0882. Bỏ C2 có Accuracy cao nhất (82.81%).
- Cả 16/16 bộ evaluation có đủ prediction với ID duy nhất, cùng cohort/nhãn trong từng dataset, `n_invalid = 0` và `invalid_rate = 0%`. Confusion matrix khớp prediction đã lưu.
- *15/16 manifest chính ghi `complete`. Riêng `Reveal/Ablations/Full-cai-tien/test/full_cai_tien_manifest.json` hiện ghi `prepared_before_inference`, trong khi `evaluation/evaluation.json` và `evaluation/predictions.jsonl` có đủ 2.274 kết quả. Đây là bất nhất trạng thái artifact, không phải thiếu prediction; không sửa manifest lịch sử để che bất nhất này.

Nguồn: `Devign/Ablations/*/test/` và `Reveal/Ablations/*/test/`.


