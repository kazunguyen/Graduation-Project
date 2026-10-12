# Step 13 — tối ưu ngưỡng direct flip

Step này thực hiện đúng policy:

```text
c < tau_flip  -> đảo nhãn GRACE
c >= tau_flip -> giữ nhãn GRACE
```

`tau_flip` được sweep trên outer validation. Mặc định tối ưu F1, có thể đặt
`--min-recall` để không cho phép recall validation giảm dưới mức baseline.
Không gọi GRACE, LLM, Vertex hay GPU.

```bash
python step_13_direct_flip_policy/src/select_direct_flip_threshold.py \
  --predictions step_09_reliability_model/output/reliability_run_v3/validation_predictions.jsonl \
  --output-dir step_13_direct_flip_policy/output/validation_f1_v2 \
  --objective f1 \
  --min-recall 0.7736883320281911 \
  --grid-step 0.01
```

Kết quả hiện tại trên validation:

```text
tau_flip = 0.38
flipped = 25/2715
F1: 0.5955 -> 0.6010
Recall: 0.7737 -> 0.7815
MCC: 0.0479 -> 0.0626
```

Artifact:

* `direct_flip_policy.json`: threshold đã chọn và trạng thái bật/tắt.
* `direct_flip_selection.json`: toàn bộ sweep và metric.
* `validation_final_predictions.jsonl`: nhãn sau policy trên validation.

Đây mới là policy exploratory được chọn trên validation; phải freeze cùng model
và provenance trước khi áp dụng một lần trên test.

## Áp dụng policy frozen lên test

Trước hết materialize riêng test features. Lệnh này chỉ đọc artifact Stage 07,
không gọi LLM/API và không ghi nhãn test vào feature file:

```bash
python step_08_reliability_data/src/materialize_reliability_table.py \
  --stage07-dir step_07_grace_staged \
  --audit-report step_08_reliability_data/output/staged_grace_audit.json \
  --output-dir step_08_reliability_data/output/reliability_table_posthoc_v4_with_test \
  --include-test-features \
  --allow-posthoc-provenance
```

Sau đó áp dụng model Step 09 và policy Step 13 đã đóng băng. Không chạy lại
threshold sweep trên test:

```bash
python step_13_direct_flip_policy/src/apply_direct_flip_policy.py \
  --bundle step_09_reliability_model/output/reliability_run_v3/reliability_bundle.joblib \
  --test-features step_08_reliability_data/output/reliability_table_posthoc_v4_with_test/outer_test_features_sealed.jsonl \
  --policy step_13_direct_flip_policy/output/validation_f1_v3/direct_flip_policy.json \
  --output-dir step_13_direct_flip_policy/output/test_f1_v3
```

Chỉ khi muốn tính metric cuối cùng mới chạy lệnh dưới đây; labels được lấy từ
`units.jsonl` ở bước đánh giá, không đưa vào model/policy:

```bash
python step_13_direct_flip_policy/src/evaluate_direct_flip_test.py \
  --predictions step_13_direct_flip_policy/output/test_f1_v3/test_final_predictions.jsonl \
  --units step_07_grace_staged/output/devign/01_units/units.jsonl \
  --output-dir step_13_direct_flip_policy/output/test_f1_v3_metrics
```

Nếu bị gián đoạn, chạy lại từng lệnh với `--resume`. Nếu muốn thay đổi policy,
phải tạo output directory mới; không ghi đè artifact cũ.

### Lỗi tương thích scikit-learn

`reliability_run_v3` được serialize bằng scikit-learn `1.5.2`. Hãy dùng đúng
phiên bản trong environment chạy bước 2:

```bash
python -m pip install scikit-learn==1.5.2
python -c "import sklearn; print(sklearn.__version__)"
```

Không chỉ hạ phiên bản rồi chạy lại bước 2 nếu đã tạo output dở dang; thư mục
đích phải còn nguyên hoặc dùng `--resume`. Nếu muốn giữ scikit-learn `1.6.1`,
phải train lại reliability model và sweep lại threshold trên validation; không
được dùng trực tiếp `tau_flip=0.38` với model mới.
