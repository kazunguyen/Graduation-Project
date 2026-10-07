# Step 10 — validation-only cascade policy evaluation

Đây là bước đánh giá policy reliability trên outer validation trước khi có
verifier. Nó không phải final test cascade: review routes chưa được giải
quyết, direct flip đang tắt, và tất cả final labels trong báo cáo vẫn là nhãn
GRACE ban đầu.

Chạy từ thư mục project:

```bash
python step_10_cascade_evaluation/src/evaluate_validation_policy.py \
  --reliability-run step_09_reliability_model/output/reliability_run_v3 \
  --output-dir step_10_cascade_evaluation/output/validation_policy_v2 \
  --allow-exploratory
```

Artifact `validation_cascade_report.json` ghi input hashes, metric GRACE,
Brier của reliability, coverage/error theo từng route và xác nhận `test_used:
false`. Nếu bị gián đoạn, chạy lại với `--resume`; input hash phải giống hệt.

Bước tiếp theo sau báo cáo này là tích hợp verifier cho hai route review trên
validation. Chỉ sau khi verifier, policy và provenance được freeze mới được
chạy final cascade trên test.
