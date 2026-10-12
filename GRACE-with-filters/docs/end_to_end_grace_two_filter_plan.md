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

## 2. Trạng thái hiện tại (01-10-2026)

| Thành phần | Trạng thái | Evidence/artifact |
| --- | --- | --- |
| Step 01 – manifest | Hoàn thành | 27,156 mẫu: train 21,726, validation 2,715, test 2,715. |
| Step 02 – feature index | Hoàn thành | Static features và tham chiếu cache BGE đã audit theo hash. |
| Step 03 – feature materialization | Hoàn thành trên Vertex | `gs://grace-filter-grace-enhanced-2026/grace-filter/step_03/runs/20260929T152129Z/` |
| Step 04 – pre-filter train | Hoàn thành trên Vertex | `gs://grace-filter-grace-enhanced-2026/grace-filter/step_04/runs/20260930T015621Z/` |
| Step 07 – staged GRACE/OOF predictions | Hoàn thành, **post-hoc attested** | `step_07_grace_staged/output/devign/`: 27,153 execution units, 27,156 raw records; coverage đầy đủ, prediction nhị phân và retrieval leakage-safe. Đang dùng V2 BGE/BM25/SimSBT + MMR; security-aware retrieval/contrastive ICL của Hiếu chưa được áp dụng. Provenance pre-run chưa được xác minh vì run cũ không ghi `grace_version`/`cache_key`. |
| Step 08 – reliability table | Hoàn thành, **post-hoc attested** | `step_08_reliability_data/output/reliability_table_posthoc_v3/`: train OOF 21,726 dòng, validation 2,715 dòng; dùng score evidence, không dùng demo count/ratio; không ghi test label. |
| Step 09 – reliability model | Đã chạy baseline, exploratory-only | `step_09_reliability_model/output/reliability_run_v3/`: logistic và histogram gradient boosting, calibration sigmoid; chọn `histgb` theo Brier/ECE trên validation. |
| Step 10 – validation policy evaluation | Hoàn thành, **validation-only** | `step_10_cascade_evaluation/output/validation_policy_v2/`: route/error report; chưa có verifier LLM và chưa chạy test. |
| Step 11 – verifier baseline | Đã đánh giá, **chưa deploy** | `step_11_verifier_baseline/output/score_margin_v1/`: signed retrieval-score margin, không gọi API; accuracy +0.0029 nhưng F1/MCC giảm nên chưa dùng. |
| Step 12 – LLM verifier request preparation (**optional Phase F**) | Đã tạo request, **chưa gọi API** | `step_12_llm_verifier/output/validation_requests.jsonl`: 2,715 validation review requests; có resume/cache metadata, không chứa test target. Không phải thành phần bắt buộc của reliability model. |
| Step 13 – direct-flip threshold policy | Đã sweep trên validation, **exploratory**; script áp dụng test đã viết, chưa chạy test | `step_13_direct_flip_policy/output/validation_f1_v3/`: chọn `tau_flip=0.38` theo F1 với recall không giảm; đảo 25/2.715 mẫu. `apply_direct_flip_policy.py` chỉ áp dụng policy frozen; `evaluate_direct_flip_test.py` là lệnh đánh giá một lần trên test. |
| Step 14 – external Reveal full cascade | v2 đã chạy đến đánh giá sealed test; v1 giữ nguyên để audit | `step_14_external_reveal_test/notebooks/01_cpu_full_external_reveal_pipeline.ipynb` điều phối pre-filter → GRACE → reliability/direct-flip → evaluation; `02_gpu_feature_materialization.ipynb` materialize BGE/SimSBT. `output/step_14_00_reveal_external_test_v1/` có 2.270 mẫu sau khi loại duplicate nhãn xung đột; không overlap code-hash với Devign; labels tách khỏi input. GraphVerb v2 dùng `joern-parse --output` + `joern-export --format neo4jcsv`, fail-fast khi gặp placeholder; v2 đã tạo 2.238 responses và report `output/step_14_13_external_evaluation_v2/`; các artifact v1 được giữ nguyên. |
| Step 15 – Devign outer-test holdout benchmark | Code/notebook đã tạo; LLM đã chạy 2,689/2,690, còn 1 `parse_failed` cần resume | `step_15_devign_holdout_benchmark/notebooks/01_devign_holdout_full_pipeline.ipynb` dùng chính implementation Step 14 v2 trên Devign outer test. Không train lại; prefilter/retrieval/reliability/direct-flip đều freeze từ các step trước; nhãn được giữ riêng đến cell evaluation. Chưa chạy reliability/cascade/evaluation vì preflight vẫn thiếu một binary response. |
| Cascade final evaluation | Chưa làm | Chỉ chạy một lần trên untouched test. |

### Ghi chú provenance Step 07–09

Step 07 hiện đã có code để freeze execution contract trước khi chạy và ghi
execution trace sau đó (`freeze_execution_contract.py`,
`write_execution_traces.py`). Tuy nhiên các response đang dùng được tạo trước
khi cơ chế này được bật. Vì vậy audit hiện tại có:

```text
integrity_passed: true
posthoc_attested: true
provenance_verified: false
```

Đây là đủ cho phân tích exploratory và baseline nội bộ, nhưng chưa đủ để gọi
là thí nghiệm GRACE reproducible/final. Muốn xác minh provenance pre-run phải
chạy lại Stage 07 với execution contract/traces đã freeze; việc đó có thể phát
sinh lại chi phí LLM. Không dùng bảng post-hoc để claim kết quả test cuối.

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
| Retrieval score evidence/margin | Không | Có | Đo chênh lệch bằng chứng giữa demo vulnerable và non-vulnerable; không dùng demo count/ratio vì retrieval cố định 2–2. |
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

### D4. Trạng thái artifact hiện tại

Run staged hiện tại đã thỏa các kiểm tra coverage, binary response,
raw-record expansion và retrieval isolation. Bảng Step 08 đã materialize đúng
21,726 OOF train records và 2,715 outer-validation records. Đây là một
OOF-like, post-hoc-attested run; nó không thay thế yêu cầu provenance pre-run
cho bản final. Không cần gọi lại API để tiếp tục exploratory Step 09, nhưng
phải gọi lại nếu mục tiêu là final provenance-verified result.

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

Baseline đã triển khai ở Step 09 dùng feature tabular hiện có (nhãn GRACE,
điểm/margin retrieval, score evidence theo label và latency), không dùng raw
code/BGE embedding. Vì retrieval cố ý lấy hai demo mỗi nhãn, model không dùng
demo count/ratio. Hai model được thử là logistic regression và histogram
gradient boosting; xác suất được calibration bằng cross-validation nội bộ trên
OOF train. Outer validation chỉ dùng để so sánh và chọn policy.

Step 10 đã đánh giá policy đó trên 2,715 outer-validation records. Vì
`tau_keep=1.0`, không có record nào được auto-keep; 789 record vào
`uncertain_review` và 1,926 record vào `low_confidence_review`. Đây chỉ là
phân tích route/error để chuẩn bị verifier, không phải kết quả cascade cuối.

Step 11 đã thử verifier baseline dựa trên signed retrieval-score margin thay vì
demo ratio. Verifier đổi 1,348/2,715 prediction; accuracy tăng `0.0029` nhưng
F1 giảm `0.0955` và MCC giảm `0.0290`, nên baseline chưa được deploy. Cần
verifier dùng tín hiệu bổ sung (security relevance, LLM/Hiếu hoặc feature
retrieval khác) trước khi đánh giá lại.

### E2. Calibration

Trên outer validation, đánh giá `none`, Platt, isotonic, beta calibration
(nếu thêm dependency). Chọn theo Brier/ECE và reliability diagram, không chỉ
accuracy. Output là calibrated `c = P(GRACE correct)`.

Kết quả exploratory hiện tại chọn `histgb` với Brier `0.2472`, ROC-AUC
`0.5563`, PR-AUC `0.5536`, ECE `0.0166`. Không có ngưỡng nào đạt precision
reliability 0.90 trên validation, nên policy v1 đặt `tau_keep=1.0`,
`tau_review=0.5` và tắt direct flip. Các ca hiện tại đều đi vào
`uncertain_review` hoặc `low_confidence_review`; verifier chưa được tích hợp.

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

Với policy direct flip, Step 13 đã sweep `tau_flip` trên validation thay vì mặc
định dùng `0.5`. Cấu hình hiện tại tối ưu F1 và áp ràng buộc recall không thấp
hơn baseline GRACE; kết quả exploratory chọn `tau_flip=0.38`, cải thiện F1 từ
`0.5955` lên `0.6010` và MCC từ `0.0479` lên `0.0626`. Chưa được áp dụng lên
test.

Reliability model và các ngưỡng ở Phase E không tự gọi GRACE/LLM lần nữa. Chúng
chỉ tính `c`, phân vùng `keep/review/low-confidence` và áp dụng policy đã freeze.
Verifier ở Phase F là một thành phần tùy chọn cho vùng review; có thể thay bằng
human review hoặc giữ nhãn GRACE kèm trạng thái `needs_review`.

---

## 9. Phase F — Verifier / tích hợp cải tiến Hiếu

Verifier chỉ nhận các ca reliability mơ hồ hoặc thấp, không chạy cho toàn bộ
dataset. Interface tối thiểu:

```text
Input: code, g, top-k demos, retrieval metadata, GRACE trace
Output: verified label, confidence, reason_code, verifier_version
```

Plan này không định nghĩa Hiếu verifier là một model cụ thể (ML/rule-based hay
LLM), và repository hiện chưa có implementation Hiếu riêng. Vì vậy không được
đồng nhất “Hiếu verifier” với việc gọi LLM lần hai. Step 12 chỉ là một prototype
LLM verifier tùy chọn theo nhánh “một LLM prompt xác minh độc lập”; có thể bỏ qua
nếu chọn policy toán học hoặc human review.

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
4. **Nếu cần kết quả final:** chạy lại staged GRACE với execution contract và
   trace đã freeze; nếu chỉ exploratory thì giữ artifact post-hoc hiện tại và
   không phát sinh LLM cost.
5. Với artifact đã có, baseline reliability Step 09, validation policy
   evaluation Step 10 và verifier consensus baseline Step 11 đã hoàn thành;
   consensus baseline không cải thiện nên không deploy.
6. Freeze direct-flip policy Step 13 (`tau_flip=0.38`) nếu giữ được cải thiện
   trên validation và chấp nhận trade-off F1/recall đã ghi trong report.
7. **Tùy chọn:** tích hợp Hiếu/LLM verifier cho uncertain band, chỉ chạy trên
   validation trước. Step 12 đã tạo 2,715 request; chỉ chạy Vertex sau khi
   kiểm tra cost, ghi version/route/cost và resume được các request lỗi. Nếu
   không chọn verifier, giữ policy review bằng công thức và/human review.
8. Viết batch cascade runner có route log/cost log/fallback.
9. Freeze model, calibration, thresholds, prompt và retrieval index.
10. Chạy final ablation và **một** test experiment frozen.
11. Viết báo cáo so sánh GRACE gốc, GRACE cải tiến, pre-filter-only,
    reliability-only và full cascade.

### Bổ sung sau khi audit GraphVerb

Adapter GraphVerb cũ gọi `joern-parse <input_dir> <output_dir>` và nuốt lỗi,
trong khi Joern bundle hiện tại yêu cầu `joern-parse <input_dir> --output
<cpg_file>` rồi `joern-export <cpg_file> --format neo4jcsv --out <dir>`. Vì vậy
toàn bộ graph artifact cũ có thể là placeholder dù stage đã checkpoint xong.
Step 14 v2 dùng `step_14_external_reveal_test/src/graphverb_joern.py` và
`run_graphverb.py`, fail-fast khi không có node/edge hoặc còn placeholder. Khi
rerun, giữ lại các artifact prefilter/retrieval thành công; chỉ tạo graph,
request, response và các artifact downstream ở version `v2`.

Step 15 là benchmark đối chứng trên Devign outer test. Nó không được dùng để
fit, calibrate hoặc chọn threshold. Retrieval candidates Step 07 được subset
về test query nhưng demo vẫn chỉ từ outer train. Chỉ cell LLM Step 15.08 mới
phát sinh API cost; kết quả chỉ được mở nhãn ở Step 15.13.

## 13. Tiêu chí kết thúc

Pipeline chỉ được coi là hoàn chỉnh khi có đủ:

- artifact/version hash cho cả hai model;
- OOF GRACE provenance pre-run đã xác minh cho reliability model (artifact hiện
  tại mới chỉ post-hoc attested);
- routing thresholds được chọn ngoài test;
- test predictions và route traces tái tạo được;
- báo cáo detection + safety + cost;
- fallback behavior được kiểm thử;
- kết luận trung thực: nếu pre-filter không tiết kiệm call ở ràng buộc recall
  đã chọn, phải báo rõ thay vì tuyên bố có hiệu quả.
