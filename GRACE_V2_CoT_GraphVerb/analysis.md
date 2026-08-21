# GRACE V2 — Phân tích điểm yếu bản Enhanced cũ & Đề xuất cải tiến

## 1. Tổng quan kết quả GRACE Enhanced v1 (C1–C4)

### 1.1 Devign Dataset (Balanced, ~45% vuln)

| Hệ thống | Accuracy | Precision | Recall | F1 | MCC |
|:---|:---:|:---:|:---:|:---:|:---:|
| Baseline (basep) | 53.57% | 47.91% | 48.97% | 48.44% | 0.0622 |
| GRACE Enhanced (C1+C2+C4) | 51.99% | 46.01% | 45.03% | 45.51% | 0.0262 |
| GRACE+GEPA (C1+C2+C3+C4) | 46.28% | 44.80% | 88.38% | 59.46% | 0.0122 |

### 1.2 Reveal Dataset (Imbalanced, ~9% vuln)

| Hệ thống | Accuracy | Precision | Recall | F1 | MCC |
|:---|:---:|:---:|:---:|:---:|:---:|
| Baseline (basep) | 53.47% | 9.25% | 40.87% | 15.09% | -0.0257 |
| GRACE Enhanced (C1+C2+C4) | 62.45% | 12.86% | 46.96% | 20.19% | 0.0696 |
| GRACE+GEPA (C1+C2+C3+C4) | 87.35% | 15.48% | 5.68% | 8.31% | 0.0350 |

---

## 2. Phân tích điểm yếu chi tiết

### 2.1 🔴 CPG Graph — Dạng RAW gây nhiễu cho LLM

**Triệu chứng**: Trên Devign, GRACE Enhanced (C1+C2+C4) **thấp hơn** Baseline ở tất cả metrics (F1: 45.51% vs 48.44%). Thêm graph context vào prompt lại khiến kết quả tệ đi.

**Nguyên nhân gốc rễ**:

1. **Node format không có ngữ nghĩa**: Joern xuất CPG ở dạng `MethodParameterIn(int x) Local(y) CallExpression(memcpy)...` — là chuỗi ghép nối không có cấu trúc. LLM phải đoán ý nghĩa từ text thô.

2. **Edge format là IDs ngẫu nhiên**: `3->5[CDG] 5->8[DDG]` — LLM không biết node 3 là gì, node 5 là gì. Thông tin graph vô nghĩa khi tách khỏi node definitions.

3. **Truncation bạo lực**: Node bị cắt ở 2000 chars, edge cũng 2000 chars. Một hàm dài có thể có hàng nghìn node/edge → truncation cắt mất đúng phần quan trọng (sink functions ở cuối).

4. **Prompt không hướng dẫn LLM đọc graph**: Template chỉ ghi "The node information of the function is as follows:" rồi dump text — không có context nào giúp LLM hiểu cách sử dụng thông tin này.

**Bằng chứng định lượng**: So sánh Baseline vs Enhanced trên Devign:
```
Accuracy: 53.57% → 51.99%  (↓1.58%)
F1:       48.44% → 45.51%  (↓2.93%)
MCC:      0.0622 → 0.0262  (↓0.0360)
```
→ Graph information hiện tại đang **gây hại** thay vì giúp ích.

---

### 2.2 🔴 GEPA Prompt — Over-optimize, Recall-bias

**Triệu chứng**: GEPA prompt trên Devign đẩy Recall lên 88.38% nhưng MCC chỉ 0.0122 (gần random). Trên Reveal, GEPA lại quá conservative (Recall chỉ 5.68%).

**Nguyên nhân gốc rễ**:

1. **Metric scoring asymmetric**: FN bị phạt nặng (-0.5) trong khi FP = 0.0. Điều này dạy GEPA rằng "predict Vulnerable bừa tốt hơn predict Non-vulnerable sai" → trên Devign, GEPA sinh prompt có câu "When in doubt, prefer 'Vulnerable'" → gần như predict tất cả là Vulnerable.

2. **Search space hẹp**: `auto="medium"` chỉ ~100 API calls, GEPA chưa đủ iterations để tìm prompt cân bằng.

3. **Overfitting trên validation set nhỏ**: Chỉ 200 samples validation → GEPA learn tricks cụ thể cho 200 samples thay vì generalize.

4. **Không transfer giữa datasets**: Prompt optimize cho Devign (balanced) hoàn toàn sai cho Reveal (imbalanced) và ngược lại. Không có cơ chế adaptation.

---

### 2.3 🟠 Stratified Demo Selection — Quá đơn giản

**Triệu chứng**: Demo selection hiện tại chỉ lấy Top-1 Vuln + Top-1 Non-vuln. Đây là cải tiến so với GRACE gốc (lấy bừa) nhưng vẫn có vấn đề:

1. **Chỉ 2 demos (1 vuln + 1 non-vuln)**: Quá ít để LLM learn được pattern. GRACE gốc dùng 1 demo, bản enhanced dùng 2 — chênh lệch không đáng kể.

2. **Similarity-only retrieval**: RRF fusion chỉ tối ưu similarity (semantic + lexical + syntactic). Nhưng demo tốt nhất cho vulnerability detection không phải demo giống nhất — mà là demo **có cùng vulnerability pattern**.

3. **Không có diversity**: Nếu top-1 vuln demo cùng project/cùng pattern với test function, nó có thể giống nhau quá mức (nearly duplicate) → LLM copy kết luận thay vì phân tích.

4. **Demo code quá dài (3000 chars) nhưng không tóm tắt**: LLM phải đọc 3000 chars demo code + 4000 chars test code + 4000 chars graph = ~11000 chars prompt. Phần lớn context window bị chiếm bởi code thô.

---

### 2.4 🟠 Prompt Template — Thiếu hướng dẫn suy luận

**Vấn đề cụ thể**:

1. **Basep prompt yêu cầu output binary**: "output either 'Vulnerable' or 'Non-vulnerable'" — không hướng dẫn LLM suy luận. LLM thường đoán mà không phân tích.

2. **Template ghép nối tuyến tính**: `code + task + graph_nodes + graph_edges + demos` — không có section headers, không có delimiter rõ ràng. LLM khó phân biệt đâu là code test, đâu là demo.

3. **Không có Chain-of-Thought**: Không yêu cầu LLM phân tích từng bước trước khi kết luận. Research cho thấy CoT cải thiện đáng kể accuracy trên reasoning tasks.

---

## 3. Các cải tiến áp dụng trong GRACE V2

### 3.1 C5: Graph Verbalization — Chuyển CPG thành ngôn ngữ tự nhiên

**Tham khảo**: "Talk like a Graph" (Fatemi et al., ICLR 2024) — nghiên cứu hệ thống cho thấy LLM hiểu graph description dạng text tốt hơn graph dạng structured nhiều lần.

**Thay đổi cụ thể**:
- Parse `nodes.csv` để map node ID → (type, code)
- Parse `edges.csv` để lấy (src_id, dst_id, edge_type)
- Chuyển thành mô tả NL có cấu trúc:

```
Data Flow Analysis:
- Variable 'buf' defined at line 5 (malloc) flows to line 12 (memcpy) [DDG]
- Parameter 'size' used at line 8 (array access) without bounds check [DDG]

Control Flow:
- If-condition at line 7 controls lines 8-15 [CDG]
- Error path at line 10 does NOT free 'buf' before return [CDG]

Dangerous API calls:
- memcpy(buf, src, len) at line 12 — potential buffer overflow
- malloc(size) at line 5 — unchecked return value
```

**Tại sao hiệu quả**: LLM vốn được train trên text, không phải trên graph serialization. Chuyển sang NL cho phép LLM apply security reasoning trực tiếp mà không cần decode graph format.

---

### 3.2 C6: Graph Slicing — Chỉ giữ sub-graph liên quan vulnerability

**Tham khảo**: "SVulD" (2023) — Program slicing trên CPG để extract minimal vulnerability-relevant sub-graph.

**Thay đổi cụ thể**:
- Từ node list, identify "sink nodes" = nodes chứa dangerous API calls (`strcpy`, `memcpy`, `malloc`, `free`, `sprintf`, `gets`, v.v.)
- Backward slice: từ sink nodes, traverse ngược qua DDG (data dependency) và CDG (control dependency) để tìm tất cả nodes ảnh hưởng đến sink
- Chỉ giữ lại sub-graph này để verbalize, bỏ tất cả nodes không liên quan

**Tại sao hiệu quả**: Một hàm 200 dòng có thể chỉ có 1 dòng nguy hiểm. Thay vì dump 200 nodes, chỉ cần 10-20 nodes liên quan → giảm noise, tăng signal-to-noise ratio.

---

### 3.3 C7: Chain-of-Thought Prompt — Hướng dẫn LLM suy luận có cấu trúc

**Tham khảo**: "LLM4Vuln" (2024) — Áp dụng CoT đặc biệt cho vulnerability detection, kết hợp CPG context.

**Prompt template mới**:
```
[Function Under Analysis]
{code}

[Security-Relevant Graph Analysis]
{verbalized_cpg_slice}

[Reference Examples]
Example 1 (Vulnerable): {demo_vuln_summary}
Example 2 (Non-vulnerable): {demo_nonvuln_summary}

[Analysis Instructions]
Analyze this C/C++ function for security vulnerabilities. Think step by step:

Step 1 — Identify dangerous operations and external inputs:
List all potentially dangerous function calls, pointer operations, and user-controlled data.

Step 2 — Trace data flow from sources to sinks:
Using the graph analysis above, trace how data flows from inputs to dangerous operations.

Step 3 — Check security properties:
For each dangerous operation, verify: bounds checking, null validation, integer overflow, use-after-free, memory leaks on error paths.

Step 4 — Compare with reference examples:
Note similarities and differences with the provided examples.

Step 5 — Final verdict:
Based on your analysis, output exactly 'Vulnerable' or 'Non-vulnerable'.
```

**Tại sao hiệu quả**: CoT ép LLM phải suy luận qua từng bước thay vì đoán. Mỗi bước thu hẹp không gian quyết định, giảm cả FP và FN.

---

### 3.4 C8: MMR Demo Selection — Đa dạng hóa demonstrations

**Tham khảo**: "What Makes Good In-Context Examples for GPT-3?" (Liu et al., 2022) — Diversity + representativeness quan trọng hơn pure similarity.

**Thay đổi cụ thể**:
- Tăng số demo: Top-2 Vuln + Top-2 Non-vuln = 4 demos
- Sử dụng Maximal Marginal Relevance (MMR) thay vì top-k thuần túy:

$$\text{MMR}(d) = \lambda \cdot \text{sim}(q, d) - (1-\lambda) \cdot \max_{d' \in S} \text{sim}(d, d')$$

Với $\lambda = 0.6$ (ưu tiên relevance hơn diversity một chút)

- Demo code được tóm tắt xuống ~500 chars thay vì 3000 chars, kèm label + lý do ngắn gọn

**Tại sao hiệu quả**: 4 demos đa dạng cho LLM nhiều góc nhìn hơn. MMR tránh việc 2 demos gần giống nhau (redundancy).

---

### 3.5 C9: Self-Consistency — Giảm variance bằng majority voting

**Tham khảo**: "Self-Consistency Improves Chain of Thought Reasoning" (Wang et al., ICLR 2023).

**Thay đổi cụ thể**:
- Query LLM 3 lần với temperature=0.7
- Lấy majority vote cho verdict cuối cùng
- Nếu 3 votes khác nhau → fallback về vote có confidence cao nhất

**Trade-off**: Tăng chi phí API 3x. Có thể tắt qua config flag `USE_SELF_CONSISTENCY = True/False`.

---

## 4. Tổng kết: So sánh v1 vs v2

| Thành phần | GRACE Enhanced v1 | GRACE V2 (CoT+GraphVerb) |
|:---|:---|:---|
| **Graph input** | Raw node/edge strings, truncated 2000 chars | Verbalized NL + Sliced sub-graph |
| **Prompt style** | Ghép nối tuyến tính, không CoT | Structured CoT 5 bước |
| **Demo selection** | Top-1 vuln + Top-1 non-vuln, similarity-only | Top-2+2 MMR, diversity-aware |
| **Demo format** | Full code 3000 chars | Summarized 500 chars + reason |
| **Inference** | Single query, temp=0 | Self-consistency 3 queries (optional) |
| **Dataset support** | Separate notebooks per dataset | Unified notebook, config-driven |

---

## 5. Bài báo tham khảo chính

| # | Bài báo | Ý tưởng áp dụng | Link |
|---|---------|-----------------|------|
| 1 | Talk like a Graph (ICLR 2024) | Graph verbalization | https://arxiv.org/abs/2310.04560 |
| 2 | LLM4Vuln (2024) | CoT cho vulnerability detection | https://arxiv.org/abs/2401.16185 |
| 3 | Self-Consistency (ICLR 2023) | Majority voting | https://arxiv.org/abs/2203.11171 |
| 4 | What Makes Good ICL Examples (2022) | MMR demo selection | https://arxiv.org/abs/2101.06804 |
| 5 | SVulD (2023) | Program slicing trên CPG | Google Scholar: "SVulD program slicing vulnerability" |
| 6 | SEGVD (2023) | Graph simplification | https://arxiv.org/abs/2302.09022 |
| 7 | LineVul (ICSE 2022) | Line-level attention | https://dl.acm.org/doi/10.1145/3510003.3510069 |
