# V2 retrieval ablation — Devign

- Query: 2733; train pool: 21854; seed: 42.
- C8 được cô lập bằng so sánh stratified RRF không MMR với stratified RRF + MMR (lambda=0.6).
- V2 chọn 4 demo/query, nên Security Relevance@5 ở đây là trung bình trên top-4 thực tế, không phải Recall@5 IR chuẩn.

| Variant | Security Relevance@1 | Security Relevance@5 (selected top-4) | Label Agreement@1 (%) | Vuln Target Correct Demo@1 (%) | Dangerous Demo Count | Target-label coverage (%) | Dual-label coverage (%) | Avg selected demos | Mean pairwise demo cosine | Latency (ms/query) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| global_rrf_top4 | 0.6847 | 0.6873 | 48.8108 | 78.636 | 93 | 98.9023 | 95.9385 | 4.0 | 0.9864 | 3.591 |
| stratified_rrf_no_mmr | 0.6718 | 0.6614 | 44.5298 | 100.0 | 91 | 100.0 | 100.0 | 4.0 | 0.9873 | 3.4125 |
| v2_c8_mmr_stratified | 0.6718 | 0.6491 | 44.5298 | 100.0 | 91 | 100.0 | 100.0 | 4.0 | 0.866 | 0.2823 |

## Lưu ý diễn giải
- Security relevance là security-signature proxy tự động, không phải nhãn relevance do chuyên gia gán.
- MMR có tác dụng chính ở diversity; xem `Mean pairwise demo cosine` cùng Target-label coverage, không chỉ nhìn Label Agreement@1.
- C5/C6/C7 không được kết luận bằng benchmark này vì chúng tác động vào graph/context/prompt.
