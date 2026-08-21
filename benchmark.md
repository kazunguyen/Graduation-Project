# GRACE — benchmark đối chiếu

Tài liệu này tách rõ hai loại số liệu:

- **Paper reference:** trích từ bài báo GRACE, là mốc công bố với GPT-4.
- **Local run:** số liệu sinh từ các pipeline trong repository. Chúng không được xem là tái lập trực tiếp của paper nếu LLM, split, phiên bản Joern, số mẫu hay prompt khác nhau.

Nguồn paper: [GRACE Empowering LLM-based software vulnerability detection with graph structure and in-context learning.pdf.md](<../GRACE Empowering LLM-based software vulnerability detection with graph structure and in-context learning.pdf.md>).

## Điều kiện thí nghiệm trong bài báo

| Hạng mục | Thiết lập paper |
|---|---|
| LLM | GPT-4 |
| Split | train/validation/test = 8:1:1 |
| Phạm vi RQ1 | 100% test set |
| Phạm vi RQ2–RQ4 | 30% mẫu test, cùng tập mẫu cho các biến thể trong từng so sánh |
| Graph | Joern Code Property Graph (AST + CFG + PDG) |
| Metrics | Accuracy, Precision, Recall, F1 |
| Hạ tầng | NVIDIA GeForce RTX 4090 |

> Ghi chú tên tập dữ liệu: Table 2/3 của paper gọi tập đầu là **FFmpeg+Qemu** (22.361 hàm); phần RQ1 lại có chỗ gọi nó là **Devign**. Trong benchmark này dùng tên chuẩn của Table 2/3 là FFmpeg+Qemu, và không mặc định đồng nhất nó với file/split Devign đang chạy cục bộ.

## Paper reference — dữ liệu

| Dataset | Samples | Vulnerable | Non-vulnerable | Tỷ lệ vulnerable |
|---|---:|---:|---:|---:|
| FFmpeg+Qemu | 22,361 | 10,067 | 12,294 | 45.02% |
| Reveal | 18,169 | 1,664 | 16,505 | 9.16% |
| Big-Vul | 179,299 | 10,547 | 168,752 | 5.88% |

## Paper reference — RQ1: so sánh GRACE và baseline (Table 3)

Tất cả số dưới đây là %; dấu `—` là baseline không áp dụng theo paper.

| Method | FFmpeg+Qemu Acc | P | R | F1 | Reveal Acc | P | R | F1 | Big-Vul Acc | P | R | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| VulDeePecker | 49.91 | 46.05 | 32.55 | 38.14 | 76.37 | 21.13 | 13.10 | 16.17 | 81.19 | 38.44 | 12.75 | 19.15 |
| Russell et al. | 57.60 | 54.76 | 40.72 | 46.71 | 68.51 | 16.21 | 52.68 | 24.79 | 86.85 | 14.86 | 26.97 | 19.17 |
| SySeVR | 47.85 | 46.06 | 58.81 | 51.66 | 74.33 | 40.07 | 24.94 | 30.74 | 90.10 | 30.91 | 14.08 | 19.34 |
| Devign | 56.89 | 52.50 | 64.67 | 57.95 | 87.49 | 31.55 | 36.65 | 33.91 | 92.78 | 30.61 | 15.96 | 20.98 |
| Reveal | 61.07 | 55.50 | 70.70 | 62.19 | 81.77 | 31.55 | 61.14 | 41.62 | 87.14 | 17.22 | 34.04 | 22.87 |
| IVDetect | 57.26 | 52.37 | 57.55 | 54.84 | — | — | — | — | — | — | — | — |
| **GRACE** | **59.78** | **53.94** | **82.13** | **65.11** | **89.73** | **33.21** | **61.53** | **43.13** | **90.73** | **32.52** | **39.08** | **35.50** |

Kết luận paper: GRACE có F1 cao nhất trong cả ba dataset; mức cải thiện F1 tương đối trung bình so với sáu baseline được báo cáo là 28.65% (FFmpeg+Qemu), 62.36% (Reveal) và 75.71% (Big-Vul). Bài báo nêu Wilcoxon signed-rank test với `p < 0.05`.

## Paper reference — RQ2: bỏ graph structure (Table 4)

| Biến thể | FFmpeg+Qemu Acc/P/R/F1 | Reveal Acc/P/R/F1 | Big-Vul Acc/P/R/F1 |
|---|---|---|---|
| w/o graph | 50.93 / 45.25 / 80.19 / 57.82 | 61.29 / 27.88 / 43.26 / 33.91 | 61.94 / 26.91 / 16.77 / 20.66 |
| **GRACE** | **60.13 / 54.58 / 84.68 / 66.38** | **88.12 / 32.05 / 62.01 / 42.26** | **91.69 / 31.85 / 41.21 / 35.93** |

Paper quy đổi phần tăng F1 của graph là 14.82%, 24.64% và 73.80% theo thứ tự ba dataset.

## Paper reference — RQ3: chiến lược demonstration (Table 5)

| Dataset | Strategy | Accuracy | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|
| FFmpeg+Qemu | Zero | 50.61 | 47.61 | 84.50 | 60.91 |
|  | Random | 52.23 | 48.06 | 84.93 | 61.38 |
|  | **GRACE retrieval** | **60.13** | **54.58** | 84.68 | **66.38** |
| Reveal | Zero | 81.80 | 17.54 | 83.33 | 28.98 |
|  | Random | 76.22 | 20.23 | 41.86 | 27.28 |
|  | **GRACE retrieval** | **88.12** | **32.05** | 62.01 | **42.26** |
| Big-Vul | Zero | 63.32 | 17.21 | 50.44 | 25.66 |
|  | Random | 73.13 | 21.01 | 40.51 | 27.67 |
|  | **GRACE retrieval** | **91.69** | **31.85** | 41.21 | **35.93** |

Paper báo cáo tăng F1 trung bình 31.82% khi dùng demonstration truy xuất tương đồng nhất.

## Paper reference — RQ4: enhanced basic prompt (Table 6)

`P_d` là domain information; `P_i` là identity information.

| Dataset | Prompt | Accuracy | Precision | Recall | F1 |
|---|---|---:|---:|---:|---:|
| FFmpeg+Qemu | w/o `P_d` | 55.77 | 47.23 | 76.14 | 58.29 |
|  | w/o `P_i` | 57.13 | 48.23 | 78.11 | 59.63 |
|  | **GRACE** | **60.13** | **54.58** | **84.68** | **66.38** |
| Reveal | w/o `P_d` | 76.26 | 21.34 | 60.29 | 31.52 |
|  | w/o `P_i` | 80.41 | 28.94 | 67.22 | 40.46 |
|  | **GRACE** | **88.12** | **32.05** | 62.01 | **42.26** |
| Big-Vul | w/o `P_d` | 84.35 | 25.02 | 30.86 | 27.63 |
|  | w/o `P_i` | 87.21 | 28.99 | 33.46 | 31.06 |
|  | **GRACE** | **91.69** | **31.85** | **41.21** | **35.93** |

Paper kết luận thêm domain information tăng F1 trung bình 26.33%; ảnh hưởng của `P_d` lớn hơn `P_i`.

## Paper reference — phân loại loại lỗ hổng (Table 8)

Đây là bài toán multi-class riêng trên Big-Vul đã gán loại CWE (91 loại; lớp dưới 20 mẫu gộp thành `Remain`), **không** so sánh trực tiếp với binary detection phía trên.

| Method | Accuracy | Weighted F1 |
|---|---:|---:|
| Devign | 19.69 | 46.71 |
| Reveal | 28.36 | 49.22 |
| **GRACE** | **39.62** | **53.83** |

## Local run — các mốc đã có

### Devign cục bộ

| Pipeline | Cấu hình | Accuracy | Precision | Recall | F1 | MCC |
|---|---|---:|---:|---:|---:|---:|
| Code-Based | Baseline (code) | 54.70% | 51.55% | 41.23% | 45.81% | — |
| Code-Based | GRACE (code + raw graph + example) | 55.25% | 53.40% | 28.74% | 37.37% | — |
| Paper-Based | Baseline | 52.54% | 46.82% | 48.40% | 47.60% | — |
| Paper-Based | GRACE | 54.52% | 48.56% | 36.07% | 41.40% | — |
| Enhanced V1 | Baseline (`basep`) | 53.57% | 47.91% | 48.97% | 48.44% | 0.0622 |
| Enhanced V1 | C1+C2+C4 | 51.99% | 46.01% | 45.03% | 45.51% | 0.0262 |
| Enhanced V1 | C1+C2+C3+C4 (GEPA) | 46.28% | 44.80% | 88.38% | 59.46% | 0.0122 |
| Enhanced V2 | Baseline | 53.20% | 47.54% | 49.30% | 48.41% | 0.0562 |
| Enhanced V2 | CoT + GraphVerb + MMR | 49.36% | 45.64% | 71.82% | 55.81% | 0.0342 |

Nguồn V1: [final_comparison.json](final_comparison.json). Nguồn V2: [comparison.json](GRACE_V2_CoT_GraphVerb/devign/results/comparison.json). V2 ghi 2.733 mẫu hợp lệ.

### Reveal cục bộ

| Pipeline | Cấu hình | Accuracy | Precision | Recall | F1 | MCC |
|---|---|---:|---:|---:|---:|---:|
| Code-Based | Baseline | 66.14% | 11.97% | 36.96% | 18.09% | — |
| Code-Based | GRACE | 79.33% | 13.68% | 19.57% | 16.10% | — |
| Paper-Based | Baseline | 54.05% | 9.21% | 40.00% | 14.97% | — |
| Paper-Based | GRACE | 67.24% | 11.85% | 34.78% | 17.68% | — |
| Enhanced V1 | Baseline (`basep`) | 53.47% | 9.25% | 40.87% | 15.09% | -0.0257 |
| Enhanced V1 | C1+C2+C4 | 62.45% | 12.86% | 46.96% | 20.19% | 0.0696 |
| Enhanced V1 | C1+C2+C3+C4 (GEPA) | 87.35% | 15.48% | 5.68% | 8.31% | 0.0350 |
| Enhanced V2 | Baseline | 54.11% | 8.73% | 37.39% | 14.16% | -0.0402 |
| Enhanced V2 | CoT + GraphVerb + MMR | 45.97% | 10.77% | 59.57% | 18.24% | 0.0244 |

Nguồn V2: [comparison.json](GRACE_V2_CoT_GraphVerb/reveal/results/comparison.json). V2 ghi 2.273 mẫu hợp lệ. Dòng GEPA Reveal đã được sửa theo [analysis.md](GRACE_V2_CoT_GraphVerb/analysis.md); không dùng lại nhầm số Devign.

## Quy tắc đối chiếu

- Không kết luận “không tái lập được paper” chỉ từ chênh lệch với Table 3 khi local run dùng Qwen3-Coder/Gemini/DeepSeek thay GPT-4, split hoặc số mẫu khác, hay Joern khác phiên bản.
- Đối chiếu gần nhất với paper phải là `Grace-Paper-Based`, trên FFmpeg+Qemu/Reveal/Big-Vul, split 8:1:1, toàn bộ test RQ1 và GPT-4 (hoặc phải ghi rõ model thay thế).
- Với Reveal/Big-Vul mất cân bằng, ưu tiên F1 và MCC cạnh accuracy. Ví dụ V1 GEPA có F1 Devign cao nhưng MCC gần 0, cho thấy lệch dự đoán mạnh.
