# Kế hoạch end-to-end: GRACE + hai model đầu/cuối

## 1. Mục tiêu và nguyên tắc

Hệ thống gồm hai model học máy bao quanh GRACE:

1. **Pre-filter (đầu vào)** ước lượng `p = P(vulnerable | code)` trước khi
   gọi LLM. Nó chỉ bỏ qua những hàm cực kỳ an toàn, vì vậy giảm số lần chạy
   Joern/retrieval/LLM của GRACE.
2. **Reliability model (đầu ra)** ước lượng
   `c = P(nhãn GRACE đúng | code, bằng chứng GRACE)`. Nó không nhằm tiết kiệm
   LLM call; nhiệm vụ của nó là biết khi nào cần tin, xác minh, hoặc (chỉ khi
   đã được chứng minh trên validation) đảo nhãn GRACE.

Đầu ra cuối cùng không phải là nhãn của một model duy nhất. Nó là quyết định
theo cascade, với mục tiêu cân bằng ba yếu tố: recall lỗ hổng, chi phí LLM,
và độ tin cậy của dự đoán.

```text
                         ┌────────────────────────────────────┐
Code ── feature extraction ──> Pre-filter: P(vulnerable) = p   │
                         └────────────────────────────────────┘
                                      │
                    p <= tau_skip ───┼────> Safe (không gọi GRACE)
                                      │
                                      v
                       GRACE / GRACE-V2 / Hiếu retrieval + LLM
                                      │
                  nhãn g, demos, similarity, trace, LLM metadata
                                      │
                                      v
                     Reliability model: P(GRACE đúng) = c
                         │                 │                 │
                  c >= tau_keep       c mơ hồ          c <= tau_low
                         │                 │                 │
                     giữ nhãn g     verifier/Hiếu    đảo nhãn hoặc review
```

### Những nguyên tắc không được phá vỡ

- **Không leakage split:** duplicate theo `code_hash` phải ở cùng một split.
- **Không dùng test để chọn bất cứ thứ gì:** model, vocabulary, calibration,
  threshold, prompt, retrieval setting đều chọn ở train/validation.
- **Không dùng historical V1/V2 test output để tune:** chúng chỉ là artifact
  tham khảo nếu provenance hợp lệ.
- **Không dùng GRACE prediction in-sample để train reliability model:** nhãn
  reliability phải đến từ GRACE out-of-fold (OOF).
- **Pre-filter không dùng feature chỉ có sau GRACE:** CPG, retrieval results,
  GRACE label và LLM trace là feature của reliability model, không phải
  pre-filter.

---

## 2. Trạng thái hiện tại (30-09-2026)

| Thành phần | Trạng thái | Evidence/artifact |
| --- | --- | --- |
| Step 01 – manifest | Hoàn thành | 27,156 mẫu: train 21,726, validation 2,715, test 2,715. |
| Step 02 – feature index | Hoàn thành | Static features và tham chiếu cache BGE đã audit theo hash. |
| Step 03 – feature materialization | Hoàn thành trên Vertex | `gs://grace-filter-grace-enhanced-2026/grace-filter/step_03/runs/20260929T152129Z/` |
| Step 04 – pre-filter train | Hoàn thành trên Vertex | `gs://grace-filter-grace-enhanced-2026/grace-filter/step_04/runs/20260930T015621Z/` |
| GRACE OOF predictions | Chưa làm | Là điều kiện bắt buộc trước reliability training. |
| Reliability model | Chưa làm | Không được thay bằng GRACE prediction cũ. |
| Cascade final evaluation | Chưa làm | Chỉ chạy một lần trên untouched test. |

### Kết quả Step 4 hiện tại

- Model: logistic regression trên BGE (1,536 chiều) + static count + SimSBT
  TF-IDF.
- Calibrator được chọn: **isotonic**.
- Test ROC-AUC: **0.613**; test average precision: **0.560**.
- Chính sách hiện tại: `PREFILTER_MAX_SKIPPED_VULNERABILITIES=0`.
- `tau_skip = 0.0`, nên hiện **không có sample nào được skip**; tất cả vẫn
  đi vào GRACE. Đây là kết quả an toàn, không phải lỗi chạy.

Artifact Step 4 hiện có:

```text
models/prefilter_bundle.joblib
reports/training_config.json
reports/validation_selection.json
reports/test_metrics.json
predictions/prefilter_predictions.jsonl
```

> Lưu ý khoa học: Step 4 hiện ghi test metric ở mỗi lần train. Trước khi thử
> nhiều mức `tau_skip`, cần tách command **threshold sweep chỉ trên validation**
> để không vô tình xem test lặp lại rồi chọn cấu hình theo test.

---

## 3. Hợp đồng dữ liệu chuẩn

Mỗi record cần một định danh và lineage bất biến:

```json
{
  "record_id": "devign:123",
  "code_hash": "sha256(normalized_code)",
  "split": "train | validation | test",
  "target": 0,
  "code": "...",
  "project": "...",
  "commit_id": "..."
}
```

Mọi artifact về sau phải join bằng cả `record_id` và `code_hash`, đồng thời
fail ngay nếu thứ tự hoặc hash không khớp.

### Feature contract

| Nhóm feature | Pre-filter | Reliability model | Ghi chú |
| --- | :---: | :---: | --- |
| Static lexical/syntactic counts | Có | Có | Có trước LLM. |
| BGE-Code embedding | Có | Có | Có trước LLM. |
| SimSBT | Có | Có | Có trước LLM. |
| CPG/Joern | Không | Có thể | Chỉ tạo cho sample đã route vào GRACE. |
| Nhãn GRACE `g` | Không | Có | Meta-feature quan trọng. |
| Top-k similarity, margin top1-top2 | Không | Có | Đo retrieval ambiguity. |
| Demo label ratio/consensus | Không | Có | Đo evidence conflict. |
| Security relevance/dangerous demo | Không | Có | Tận dụng cải tiến của Hiếu. |
| LLM rationale/logprob/format error | Không | Có, nếu lưu được | Không làm crash nếu thiếu. |

---

## 4. Phase A — Data và split (đã hoàn thành)

### A1. Chuẩn hóa và chống duplicate

1. Đọc `function.json` immutable.
2. Normalize code bằng cùng normalizer có version.
3. Sinh `code_hash = sha256(normalized_code)`.
4. Group record có hash giống nhau.
5. Giữ tất cả record hợp lệ nhưng ép toàn bộ group vào cùng split.
6. Stratify label ở group-level thành train/validation/test.
7. Ghi manifest, thống kê class, danh sách conflict/hash audit.

### A2. Freeze split

Sau khi dùng manifest để train bất kỳ model nào, không thay đổi nó. Mỗi phiên
bản manifest phải có hash và configuration fingerprint trong report của mọi
run sau đó.

---

## 5. Phase B — Pre-filter trước GRACE

### B1. Materialize feature (đã hoàn thành)

Step 03 đã tạo thứ tự canonical `manifest_order.jsonl`, BGE vectors cho toàn
bộ manifest, và SimSBT cho mọi code. CPG được hoãn để tránh trả chi phí Joern
cho sample sẽ bị skip.

### B2. Train model (đã hoàn thành baseline)

Quy trình Step 04:

1. Fit `StandardScaler` cho BGE/static bằng train.
2. Fit TF-IDF vocabulary của SimSBT bằng train.
3. Ghép BGE + static + sparse SimSBT.
4. Fit class-balanced logistic regression bằng train.
5. Trên validation, so sánh `none`, `sigmoid`, `isotonic` theo Brier score
   (tie-break ECE).
6. Chọn `tau_skip` với ràng buộc số vulnerable bị skip.
7. Freeze bundle, calibrator, threshold và report.

### B3. Chọn mức tiết kiệm an toàn (việc cần làm tiếp theo)

Không chỉnh threshold trên test. Thực hiện một validation-only sweep:

| Candidate policy | Ràng buộc validation | Câu hỏi cần trả lời |
| --- | --- | --- |
| Strict | 0 vulnerable bị skip | Có thể giảm call mà không miss không? |
| Conservative | <= 1 missed vulnerable | Đổi 1 ca lấy bao nhiêu % LLM call? |
| Budgeted | <= 0.5% vulnerable skip rate | Recall loss có chấp nhận được không? |
| Cost target | ví dụ >= 10% skip | Chi phí recall là bao nhiêu? |

Mỗi policy phải ghi `tau_skip`, coverage, number of skipped safe/vulnerable,
vulnerable skip rate, expected LLM calls, và confidence interval. Chọn **một**
policy trên validation, freeze nó, rồi mới chạy cascade test một lần.

Nếu vẫn không có threshold hữu ích, giữ `tau_skip=0`: pre-filter khi đó chưa
giảm chi phí, nhưng các feature/model vẫn tái sử dụng được cho reliability
model và có thể cải thiện ở iteration sau (class weight, model tree/MLP,
feature tuning) — với toàn bộ tuning vẫn chỉ dùng train/validation.

### B4. Online/batch routing trước GRACE

Cho từng function mới:

1. Normalize + hash code.
2. Sinh static/BGE/SimSBT đúng phiên bản feature contract.
3. Load `prefilter_bundle.joblib`.
4. Tính calibrated `p_vulnerable`.
5. Nếu `p <= tau_skip`: phát nhãn `non-vulnerable`, `route_reason=prefilter_skip`.
6. Nếu `p > tau_skip`: phát `route_reason=to_grace`; chỉ lúc này gọi Joern,
   retrieval, GRACE và LLM.
7. Lưu routing log để đo actual call reduction.

---

## 6. Phase C — GRACE trên các sample được route

### C1. GRACE execution record

Mỗi GRACE call phải tạo một record có schema ổn định, kể cả khi LLM lỗi:

```json
{
  "record_id": "devign:123",
  "code_hash": "...",
  "grace_version": "v1 | v2 | hieu-enhanced",
  "prediction": 1,
  "retrieval_pool_id": "...",
  "top_k": [
    {"demo_id": "...", "label": 1, "similarity": 0.83, "security_relevance": 0.9}
  ],
  "top1_top2_margin": 0.04,
  "demo_label_consensus": 0.8,
  "llm_model": "...",
  "prompt_hash": "...",
  "raw_response_hash": "...",
  "parse_status": "ok | fallback | failed",
  "latency_ms": 0,
  "cost": {"input_tokens": 0, "output_tokens": 0}
}
```

### C2. GRACE version policy

- Freeze a concrete GRACE prompt, retrieval index, `k`, embedding model,
  parsing/fallback behavior, and Hiếu security-aware rules for one experiment.
- Do not compare two GRACE versions while changing the split or test set.
- Cache by `(code_hash, grace_version, retrieval_pool_id, prompt_hash)`; never
  reuse an LLM result whose provenance does not match.

---

## 7. Phase D — Tạo OOF data cho reliability model

Đây là phần quan trọng nhất để tránh reliability model học một ảo giác rằng
GRACE luôn đúng trên dữ liệu đã thấy.

### D1. Outer split

- **Outer train:** 21,726 record hiện tại.
- **Outer validation:** 2,715 record, dành cho calibration/threshold của
  reliability routing.
- **Outer test:** 2,715 record, tuyệt đối chưa dùng khi phát triển.

### D2. OOF GRACE trên outer train

1. Chia outer train thành K fold group-stratified (khuyến nghị K=5), theo
   `code_hash`/project nếu split logic yêu cầu.
2. Với fold `i`, retrieval demo pool chỉ lấy từ `K-1` fold còn lại.
3. Chạy GRACE cho toàn bộ sample của fold `i`.
4. Ghi GRACE prediction, retrieval metadata, LLM metadata, runtime/cost.
5. Lặp đủ K fold, ghép thành một OOF table: mỗi record có đúng **một** GRACE
   prediction được tạo khi record đó không nằm trong retrieval/training pool.
6. Tạo reliability target:

```text
correct = 1 nếu grace_prediction == ground_truth, ngược lại 0
```

### D3. Validation và test GRACE run

- Sau khi lựa chọn GRACE configuration bằng inner/OOF result, build retrieval
  pool bằng outer train và chạy GRACE cho outer validation.
- Dùng validation result để train-calibrate/select threshold reliability.
- Chỉ khi toàn bộ rule đã freeze mới chạy GRACE cho outer test bằng retrieval
  pool outer train (không dùng test làm demo).

---

## 8. Phase E — Reliability model sau GRACE

### E1. Input và target

Input tối thiểu:

```text
[code feature, GRACE label g, retrieval similarities/margins,
  demo-label distribution, security relevance, dangerous-demo indicators,
  parser/fallback state, LLM confidence/logprob nếu có]
```

Target: `correct = 1(g == y_true)` từ OOF GRACE records.

Model baseline nên là logistic regression hoặc gradient boosting có
probability calibration. Bắt đầu đơn giản để hiểu feature importance; chỉ
thử mô hình phức tạp hơn nếu validation cho thấy lợi ích rõ.

### E2. Calibration

Trên outer validation, đánh giá `none`, Platt, isotonic, beta calibration
(nếu thêm dependency). Chọn theo Brier/ECE và reliability diagram, không chỉ
accuracy. Output là calibrated `c = P(GRACE correct)`.

### E3. Quy tắc hậu GRACE

Khởi đầu bằng ba vùng:

| Điều kiện | Action | Ý nghĩa |
| --- | --- | --- |
| `c >= tau_keep` | Giữ `g` | GRACE đáng tin. |
| `tau_review < c < tau_keep` | Run verifier/Hiếu hoặc human review | Bằng chứng không chắc. |
| `c <= tau_review` | Verifier trước; chỉ flip nếu validation chứng minh | GRACE có nguy cơ sai. |

Không mặc định flip mọi mẫu `c < 0.5`. Flip chỉ hợp lệ nếu validation chứng
minh direct flip có metric tốt hơn verifier; nếu không, route sang GRACE-V2/
Hiếu verifier hoặc human review là an toàn hơn.

Nếu direct flip được chọn, nhãn vulnerability cuối có thể viết:

```text
p_final = c            nếu g = vulnerable
p_final = 1 - c        nếu g = non-vulnerable
final = vulnerable khi p_final >= tau_final
```

`tau_final` cũng phải freeze trên validation.

---

## 9. Phase F — Verifier / tích hợp cải tiến Hiếu

Verifier chỉ nhận các ca reliability mơ hồ hoặc thấp, không chạy cho toàn bộ
dataset. Interface tối thiểu:

```text
Input: code, g, top-k demos, retrieval metadata, GRACE trace
Output: verified label, confidence, reason_code, verifier_version
```

Có thể dùng GRACE-V2/Hiếu với security relevance, dangerous-demo filter,
contrastive retrieval, hoặc một LLM prompt xác minh độc lập. Cần log riêng
để so sánh:

- GRACE only;
- GRACE + reliability direct routing;
- GRACE + verifier in uncertain band;
- full cascade.

---

## 10. Phase G — Đánh giá cuối và ablation

### G1. Baseline bắt buộc

1. GRACE gốc.
2. GRACE cải tiến hiện tại của nhóm.
3. Pre-filter + GRACE (không reliability).
4. GRACE + reliability (không pre-filter).
5. Full cascade: pre-filter + GRACE + reliability + verifier.

### G2. Metric bắt buộc

| Nhóm | Metric |
| --- | --- |
| Detection | Precision, Recall, F1, MCC, ROC-AUC, PR-AUC, confusion matrix. |
| Safety pre-filter | vulnerable skip count/rate, safe skip count, coverage routed to GRACE. |
| Reliability | Brier, ECE, calibration curve, accuracy of keep/flip/review partitions. |
| Cost | # Joern runs, # retrievals, # LLM calls, input/output tokens, money, latency p50/p95. |
| End-to-end | Final error by route reason: prefilter skip / GRACE keep / verifier / flip. |

### G3. Test protocol

1. Freeze model artifact IDs, thresholds, prompts, retrieval index and cache.
2. Run one immutable test experiment.
3. Write raw predictions and trace by record.
4. Create report with confidence intervals/bootstrapping where practical.
5. Do not change configuration after reading test metrics. Mọi thay đổi phải
   quay về train/validation và tạo một experiment version mới.

---

## 11. Phase H — Deployment batch

### H1. Versioned artifacts

```text
models/
  prefilter/<run_id>/prefilter_bundle.joblib
  reliability/<run_id>/reliability_bundle.joblib
configs/
  routing/<run_id>.json
evaluation/runs/<run_id>/
```

`routing/<run_id>.json` cần chứa `tau_skip`, `tau_keep`, `tau_review`,
`tau_final`, model hashes, feature schema hash, GRACE configuration hash, và
fallback policy.

### H2. Batch worker behavior

1. Validate input schema và normalizer version.
2. Run pre-filter; persist route decision.
3. Với `to_grace`, invoke GRACE idempotently/cached.
4. Run reliability model.
5. Invoke verifier only in configured band.
6. Persist final label, route, probabilities, versions, timing and cost.
7. Emit aggregate metrics and alert nếu skip-vulnerable/audit mismatch tăng.

### H3. Fallback an toàn

- Lỗi pre-filter feature/model: route vào GRACE, không tự gắn safe.
- Lỗi GRACE/LLM/parse: `needs_review` hoặc verifier, không suy luận im lặng.
- Lỗi reliability feature thiếu: giữ GRACE label kèm `reliability_unavailable`.
- Lỗi verifier: giữ nhãn GRACE nhưng ghi trạng thái degraded hoặc route review
  theo policy đã freeze.

---

## 12. Thứ tự triển khai tiếp theo

1. **Refactor Step 4** thành `fit/calibrate` và `validation-only threshold
   sweep`, để không xem test lặp lại khi tìm trade-off `tau_skip`.
2. Chọn một pre-filter policy trên validation, freeze `prefilter_bundle` và
   `tau_skip`.
3. Chuẩn hóa GRACE trace schema và GRACE version cần dùng.
4. Xây K-fold OOF GRACE runner + cache/provenance checks.
5. Materialize OOF reliability training table.
6. Train/calibrate reliability model trên OOF train; chọn keep/review/flip
   rules trên outer validation.
7. Tích hợp Hiếu verifier cho uncertain band.
8. Viết batch cascade runner có route log/cost log/fallback.
9. Chạy final ablation và **một** test experiment frozen.
10. Viết báo cáo so sánh GRACE gốc, GRACE cải tiến, pre-filter-only,
    reliability-only và full cascade.

## 13. Tiêu chí kết thúc

Pipeline chỉ được coi là hoàn chỉnh khi có đủ:

- artifact/version hash cho cả hai model;
- OOF GRACE provenance cho reliability model;
- routing thresholds được chọn ngoài test;
- test predictions và route traces tái tạo được;
- báo cáo detection + safety + cost;
- fallback behavior được kiểm thử;
- kết luận trung thực: nếu pre-filter không tiết kiệm call ở ràng buộc recall
  đã chọn, phải báo rõ thay vì tuyên bố có hiệu quả.
