# Step 09 — reliability model (CPU)

Step này fit một model xác suất `P(GRACE đúng)` từ bảng OOF của Step 08.
Estimator được calibration bằng các fold nội bộ của `oof_train.jsonl`; bảng
`outer_validation.jsonl` chỉ dùng để so sánh model và chọn ngưỡng routing.
Không có test label trong artifact này.

Bản hiện tại hỗ trợ logistic regression và histogram gradient boosting. Với
feature tabular hiện có, đây là baseline ML phù hợp; không gọi LLM, Vertex,
Joern hoặc GPU.

## Chạy

Từ thư mục `Graduation-Project/GRACE-with-filters`:

```bash
python step_09_reliability_model/src/train_reliability_model.py \
  --table-dir step_08_reliability_data/output/reliability_table_posthoc_v3 \
  --output-dir step_09_reliability_model/output/reliability_run_v3 \
  --model both \
  --calibration sigmoid \
  --keep-precision-target 0.90 \
  --tau-review 0.50 \
  --allow-posthoc
```

`--allow-posthoc` là bắt buộc cho bảng hiện tại vì nó được attestation sau khi
chạy. Kết quả được ghi `exploratory_only: true`; không dùng nó để công bố test
cuối cùng. Một run đã hoàn tất không bị ghi đè. Dùng `--resume` để kiểm tra và
tái sử dụng run khi input hash và option giống hệt.

## Artifact và kiểm tra

* `reliability_bundle.joblib`: model đã calibration, feature schema và ngưỡng.
* `model_comparison.json`: Brier, log-loss, ROC-AUC, PR-AUC, ECE trên validation.
* `validation_predictions.jsonl`: xác suất và route của từng validation record.
* `routing_policy.json`: `tau_keep`, `tau_review`, direct flip tắt mặc định.
* `run_manifest.json`: input hash, options, provenance và xác nhận test chưa dùng.

`keep_grace` chỉ được chọn khi đạt mục tiêu precision trên validation; các vùng
còn lại đều route sang verifier/review. Không tự động đảo nhãn GRACE. Vì
retrieval luôn lấy 2 demo mỗi nhãn, model mới dùng tổng score và
`retrieval_label_score_margin`, không dùng số lượng/tỷ lệ demo vulnerable.
