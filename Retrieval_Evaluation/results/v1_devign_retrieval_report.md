# V1 retrieval ablation — Devign

- Query đánh giá: 2733; seed: 42; train pool: 21854.
- C1: semantic BGE-Code-v1 + lexical BM25 + SimSBT/BM25, Weighted RRF (0.50/0.25/0.25, k=60).
- C2: một demo Vulnerable và một demo Non-vulnerable từ hai pool riêng.

| Variant | Security Relevance@1 | Security Relevance@5 | Label Agreement@1 (%) | Vuln Target Correct Demo@1 (%) | Dangerous Demo Count | Target-label coverage (%) | Dual-label coverage (%) | Avg selected demos | Avg token Jaccard@1 | Latency (ms/query) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| semantic_only | 0.359 | 0.4999 | 45.7373 | 96.3846 | 17 | 99.7805 | 98.8291 | 5.0 | 0.0656 | 1.2973 |
| lexical_only | 0.8349 | 0.7367 | 56.824 | 52.0953 | 928 | 97.5485 | 82.4735 | 5.0 | 0.5434 | 2.0321 |
| syntactic_only | 0.8199 | 0.7142 | 53.4211 | 48.9729 | 765 | 97.2924 | 86.7545 | 5.0 | 0.4549 | 2.0385 |
| c1_weighted_rrf | 0.4188 | 0.5858 | 47.7131 | 85.6204 | 85 | 99.4877 | 97.3289 | 5.0 | 0.106 | 5.6062 |
| c1_c2_stratified | 0.4464 | 0.5522 | 44.5298 | 100.0 | 81 | 100.0 | 100.0 | 2.0 | 0.0993 | 5.4008 |

## Lưu ý diễn giải
- `Security Relevance@1/@5` là security-signature proxy text-based; dùng để so sánh nội bộ các variant V1, không phải ground truth chuyên gia.
- `Dangerous Demo Count`: demo Top-1 khác nhãn target và token Jaccard >= 0.25.
- Với `c1_c2_stratified`, Top-1 luôn là demo Vulnerable theo code V1 gốc; vì vậy đánh giá C2 chủ yếu bằng Target-label coverage và Dual-label coverage.
- Chênh lệch latency chỉ phản ánh retrieval trong notebook này; không gồm encoding BGE hay gọi LLM.
