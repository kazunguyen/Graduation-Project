# Các cải tiến GRACE đã xác định

Ngày rà soát: 2026-10-12

Tài liệu này tách ba lớp thông tin: (1) cải tiến được mô tả trong báo cáo, (2) code/artefact thực sự có trong repository, và (3) kết quả đã chạy. Không coi một dòng mô tả trong báo cáo hoặc một file cache là bằng chứng rằng một cải tiến đã được tái lập đúng trên contract hiện tại.

Nguồn đối chiếu chính:

- Báo cáo: `REPORT_TO_TEACHER/bao_cao_tong_hop_GRACE_reimplementation.md`.
- V1 lịch sử: `Graduation-Project/runs/v1-devign/setup_and_run_wsl.ipynb`, `llmpre.py`, `final_comparison.json`.
- V2 lịch sử: `Graduation-Project/GRACE_V2_CoT_GraphVerb/devign/scripts/v2_grace.py`, `devign/processed/test_v2_processed.json`, `analysis.md`.
- V1 contract-controlled hiện tại: `Graduation-Project/GRACE_V3_EnhancedV1_Contracted`.
- V2 contract-controlled hiện tại: `Graduation-Project/GRACE_V4_EnhancedV2_Contracted`.
- GEPA contract-controlled: `Graduation-Project/GRACE_V5_V1_GEPA_Contracted`.

## Kết luận nhanh

| Mã | Cải tiến | Lịch sử có code/artefact | Contract hiện tại | Kết luận dùng cho ablation |
|---|---|---|---|---|
| C1 | Tri-signal hybrid retrieval | Có trong notebook V1: BGE-Code-v1 + BM25 lexical + BM25 SimSBT + Weighted RRF + Qdrant | V3 dùng một selector label-blind với token/call/guard Jaccard; không phải implementation BGE/BM25/RRF lịch sử | Phải gọi là hai implementation khác nhau; không gộp kết quả |
| C2 | Stratified demonstration retrieval | Có: tách pool vulnerable/non-vulnerable, lấy 1 demo mỗi lớp | Có trong V3, top-1 mỗi lớp từ cùng top-50 pool | Đã đủ để test độc lập |
| C3 | DSPy + GEPA prompt optimization | Có run lịch sử và `optimized_prompt.json`; run cũ có cảnh báo dùng trainset như valset và gây class bias | V5 có protocol tách train/validation/test nhưng hiện chưa có output GEPA mới trong thư mục V5 | Chỉ dùng artifact V5 mới; không dùng run lịch sử cho claim confirmatory |
| C4 | MCC | Có trong V1 scripts/logs và V1 result JSON | Có trong contract evaluator V3/V4/ablation | Đã đủ; đây là metric, không phải thay đổi inference |
| C5 | Graph verbalization | V2 processed có trường `graph_verbal` cho 2.733/2.733 dòng | V4 gọi `graph_text(..., verbalized_slice)`; nhưng parser CPG hiện thu được 0 node ở bộ canonical test | Có scaffold, chưa đủ bằng chứng graph verbalization đúng |
| C6 | Graph slicing | Báo cáo/analysis mô tả backward slice từ sink | Code hiện tại chỉ lọc heuristic theo tên sink (`memcpy`, `strcpy`, ...), không traverse DDG/CDG thật | Chỉ ghi là heuristic slice; chưa được gọi là backward data-flow slice |
| C7 | Security CoT | V2 script có prompt 5 bước source/sink, data flow, guard, error path, demo comparison | V4 có instruction security-aware ngắn; ablation runner có arm `security_cot` | Có implementation prompt; hiệu quả phải đo bằng one-factor ablation |
| C8 | MMR demo selection | V2 processed có 4 demo mỗi dòng, nhưng script V2 inference chỉ đọc demo đã chuẩn bị; code tạo MMR không nằm trong script inference | V4/shared pipeline có MMR `0.6 * relevance - 0.4 * diversity`, 2 demo mỗi lớp | Có trong contract V4; tách riêng khỏi C2 khi ablation |

## V1 — C1 đến C4

### C1 — Tri-signal hybrid retrieval

Notebook V1 thực sự có các bước xây BGE vectors, Qdrant, BM25 trên code tokens, BM25 trên SimSBT trigrams và Weighted RRF với trọng số semantic/lexical/syntactic là `0.5/0.25/0.25`, `k=60`. Retrieval sau đó lấy top-1 độc lập từ pool vulnerable và non-vulnerable.

Điểm cần sửa khi diễn giải: V3 contract-controlled không tái dùng đúng pipeline trên. `GRACE_V3_EnhancedV1_Contracted/[src]/_shared/pipeline.py` dùng feature token/call/guard và score `0.55/0.30/0.15`. Vì vậy V3 là một reimplementation có contract và selector tương thích với mục tiêu C1/C2, không phải bằng chứng rằng BGE + BM25 + RRF đã được chạy lại.

### C2 — Stratified demonstrations

V1 history có code tách `vuln_indices` và `nonvuln_indices`, truy hồi mỗi pool rồi đưa đúng hai demo vào prompt: một vulnerable và một non-vulnerable. V3 tái lập rõ hơn với candidate pool cố định 50, không để target label đi vào ranking, sau đó chọn `per_class=1`.

### C3 — GEPA

V1 đã có output và benchmark: Devign GEPA đạt Recall 88,38% nhưng MCC 0,0122; Reveal đạt Accuracy 87,35% nhưng Recall 5,68%. Đây là bằng chứng run đã xảy ra, không phải bằng chứng prompt tốt. Notebook lịch sử còn ghi cảnh báo GEPA không có valset riêng và dùng trainset như valset, nên có nguy cơ overfit.

V5 đã sửa protocol trên giấy bằng `train_split=train`, `candidate_selection_split=validation`, `final_evaluation_split=test`, cấm test trong optimization. Tuy nhiên chưa thấy artifact `optimized_instruction.txt`/`optimization_manifest.json` trong output V5; vì thế C3 contract-controlled chưa được đánh dấu đã chạy.

### C4 — MCC

V1 `basep.py`, `llmpre.py` và notebook đều tính MCC theo confusion matrix. MCC được thêm để nhìn được trade-off TP/TN/FP/FN trên Reveal, nhưng không làm model dự đoán tốt hơn. Các bảng kết quả trong báo cáo có thể giữ lại như kết quả lịch sử, với điều kiện ghi rõ model, split và pipeline tương ứng.

## V2 — C5 đến C8

V2 history `test_v2_processed.json` có 2.733 dòng, 2.733 dòng có `node`, 2.726 dòng có `edge`, 2.733 dòng có `graph_verbal`, và 2.733 dòng có đúng 4 demonstrations. Tuy nhiên đây là JSON positional không có canonical `record_id`; đối chiếu code hash với bộ V3 canonical chỉ khớp 277/2.733 dòng. Artefact này được lưu trong thư mục Devign với nhãn legacy, không được tự động dùng cho ablation mới.

### C5/C6 — Graph verbalization và slicing

V2 inference script nhận `graph_verbal` từ processed JSON, nhưng không chứa code sinh GraphVerb/Joern slice. Shared V3/V4 code có hàm tạo graph view, nhưng hiện parser `parse_dot()` không trích được node từ các DOT đã export: bộ Devign test canonical có 2.612 record `joern_exported` nhưng `nodes_nonempty=0`; chỉ có edge được giữ lại. Vì vậy chưa thể kết luận C5 đã verbalize CPG đầy đủ.

Ngoài ra, V4 `slice`/`verbalized_slice` hiện giữ node có tên sink theo regex rồi giữ các edge đầu tiên; đó là heuristic candidate view, không phải backward slice dựa trên DDG/CDG. Báo cáo cuối cần dùng tên chính xác này.

### C7 — Security CoT

`GRACE_V2_CoT_GraphVerb/devign/scripts/v2_grace.py` có prompt 5 bước và yêu cầu verdict cuối là `Vulnerable`/`Non-vulnerable`. V4/ablation contract chuyển sang output binary `0/1`, ẩn reasoning và có instruction source/sink → data flow → guards → error paths. Đây là khác biệt về prompt contract, cần giữ cố định khi so sánh.

### C8 — MMR

V2 analysis mô tả Top-2 vulnerable + Top-2 safe và lambda 0,6. Implementation contract V4 có công thức này trong shared pipeline và manifest Devign V4 ghi `selector=mmr`, `per_class=2`, `candidate_pool_size=50`. Do đó C8 đã có code contract-controlled; V2 history chỉ chứng minh input đã có 4 demo, chưa đủ chứng minh độc lập rằng MMR là nguyên nhân.

## Kết quả thực nghiệm lịch sử cần giữ nguyên ngữ cảnh

Các số sau là kết quả trong báo cáo, dùng để mô tả lịch sử chứ không dùng làm kết quả causal của ablation mới.

| Dataset | Cấu hình | Accuracy | Precision | Recall | F1 | MCC |
|---|---|---:|---:|---:|---:|---:|
| Devign | V1 baseline | 53,57% | 47,91% | 48,97% | 48,44% | 0,0622 |
| Devign | V1 C1+C2+C4 | 51,99% | 46,01% | 45,03% | 45,51% | 0,0262 |
| Devign | V1 C1+C2+C3+C4 / GEPA | 46,28% | 44,80% | 88,38% | 59,46% | 0,0122 |
| Devign | V2 baseline | 53,20% | 47,54% | 49,30% | 48,41% | 0,0562 |
| Devign | V2 CoT + GraphVerb + MMR | 49,36% | 45,64% | 71,82% | 55,81% | 0,0342 |
| Reveal | V1 C1+C2+C4 | 62,45% | 12,86% | 46,96% | 20,19% | 0,0696 |
| Reveal | V2 CoT + GraphVerb + MMR | 45,97% | 10,77% | 59,57% | 18,24% | 0,0244 |

Diễn giải đúng: V2 tăng Recall/F1 trên Devign và Recall trên Reveal, nhưng không cải thiện đồng đều Accuracy/Precision/MCC. C1/C2/C4 của V1 có trade-off tốt hơn trên Reveal. Không được viết chung rằng “V2 tốt hơn V1” nếu không nêu metric ưu tiên.

## Quy ước cho ablation mới

- Dùng canonical `record_id`, `code_sha256`, split và contract chung; không ghép artefact theo vị trí dòng.
- Mỗi cặp control/treatment chỉ đổi một factor. C4 được báo cáo như metric chung, không tạo một arm “có MCC/không MCC”.
- Graph claim chỉ hợp lệ khi `graph_status=joern_exported`, node/edge parse được và GraphVerb được tạo từ đúng record đó.
- V2 legacy CPG/GraphVerb chỉ dùng để audit hoặc đối chiếu; không dùng trực tiếp cho Devign canonical validation/test nếu chưa đạt hash alignment.
- Chọn cấu hình trên validation; chỉ chạy test sau khi freeze. Luôn báo coverage, invalid rate, confusion matrix, MCC và balanced accuracy.
