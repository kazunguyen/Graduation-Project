# Step 11 — verifier baseline trên validation

Đây là verifier deterministic không gọi API. Vì retrieval luôn lấy 2 demo mỗi
nhãn, nó không dùng tỷ lệ/count demo vulnerable. Với các route review, nó dùng
signed retrieval-score margin:

* `sum(score_vulnerable) - sum(score_nonvulnerable) > 0`: đề xuất vulnerable;
* margin `< 0`: đề xuất safe;
* margin `= 0`: giữ nhãn GRACE.

Đây chỉ là baseline để kiểm tra hướng verifier có cải thiện validation hay
không. Không deploy và không chạy test từ bước này.

```bash
python step_11_verifier_baseline/src/evaluate_consensus_verifier.py \
  --table-dir step_08_reliability_data/output/reliability_table_posthoc_v3 \
  --step10-report step_10_cascade_evaluation/output/validation_policy_v2/validation_cascade_report.json \
  --predictions step_09_reliability_model/output/reliability_run_v3/validation_predictions.jsonl \
  --output-dir step_11_verifier_baseline/output/score_margin_v1 \
  --allow-exploratory
```

Output `verifier_validation_report.json` so sánh metric GRACE và metric sau
verifier, số prediction bị đổi, reason code và hash đầu vào. Dùng `--resume`
để kiểm tra lại một run đã hoàn tất.
