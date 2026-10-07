# Step 12 — LLM verifier tùy chọn trên validation

Đây là thành phần tùy chọn của Phase F, không phải reliability model cốt lõi.
Reliability model ở Step 09 đã dự đoán `c = P(GRACE đúng)` và Step 10 đã áp
dụng policy bằng ngưỡng; các bước đó không cần gọi LLM lần hai. Step 12 chỉ
tạo request cho verifier độc lập trên các route
`uncertain_review`/`low_confidence_review`. Builder không gọi API. Việc gọi
Vertex là lệnh riêng có `--execute`, để kiểm soát số request và chi phí.

Prototype này không phải implementation đã xác định của “Hiếu verifier”; plan
chưa định nghĩa Hiếu là ML/rule-based hay LLM. Có thể bỏ qua Step 12 và dùng
human review/policy nếu không muốn gọi LLM lần hai.

## 1. Tạo request, không tốn API

```bash
python step_12_llm_verifier/src/build_verifier_requests.py \
  --units step_07_grace_staged/output/devign/01_units/units.jsonl \
  --retrieval step_07_grace_staged/output/devign/02_retrieval/retrieval_candidates.jsonl \
  --graphverb step_07_grace_staged/output/devign/03_graphverb/graphverb.jsonl \
  --predictions step_09_reliability_model/output/reliability_run_v3/validation_predictions.jsonl \
  --output step_12_llm_verifier/output/validation_requests.jsonl
```

Kiểm tra số request trước khi chạy API:

```bash
wc -l step_12_llm_verifier/output/validation_requests.jsonl
```

Có thể tạo smoke test 20 request trước (không dùng file smoke để báo cáo cuối):

```bash
python step_12_llm_verifier/src/build_verifier_requests.py \
  --units step_07_grace_staged/output/devign/01_units/units.jsonl \
  --retrieval step_07_grace_staged/output/devign/02_retrieval/retrieval_candidates.jsonl \
  --graphverb step_07_grace_staged/output/devign/03_graphverb/graphverb.jsonl \
  --predictions step_09_reliability_model/output/reliability_run_v3/validation_predictions.jsonl \
  --output step_12_llm_verifier/output/smoke20_requests.jsonl \
  --limit 20
```

## 2. Chạy Vertex có resume

Chỉ chạy sau khi đã kiểm tra số dòng và chấp nhận chi phí. Lệnh dưới đây dùng
4 worker, output riêng và retry/resume:

```bash
source .env.gcloud
python step_07_grace_staged/src/run_llm_parallel.py \
  --requests step_12_llm_verifier/output/validation_requests.jsonl \
  --output step_12_llm_verifier/output/verifier_responses.jsonl \
  --shard-dir step_12_llm_verifier/output/_parallel_4 \
  --shard-count 4
```

Lệnh này vẫn yêu cầu `GCP_PROJECT_ID`; không chạy nếu chưa source `.env.gcloud`.
Nếu bị ngắt, chạy lại đúng lệnh trên để resume các request chưa `status=ok`.

## 3. Đánh giá verifier

```bash
python step_12_llm_verifier/src/evaluate_verifier_responses.py \
  --requests step_12_llm_verifier/output/validation_requests.jsonl \
  --responses step_12_llm_verifier/output/verifier_responses.jsonl \
  --validation step_08_reliability_data/output/reliability_table_posthoc_v3/outer_validation.jsonl \
  --output-dir step_12_llm_verifier/output/validation_result_v1
```

Không được chạy test ở bước này. Chỉ giữ verifier nếu validation cải thiện các
metric mục tiêu (F1/MCC/recall theo policy), không chỉ accuracy.
