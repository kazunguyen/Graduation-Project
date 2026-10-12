# Step 05 - Select and freeze the pre-filter routing policy

Step 04 trained the pre-filter, but its default policy required zero skipped
vulnerabilities on validation and therefore selected `tau_skip = 0`. Step 05
is a **validation-only** threshold sweep. It makes the cost/recall trade-off
visible before a single routing policy is frozen for GRACE.

This step never computes a metric from `test` records. The Step 04 prediction
file contains all splits for provenance, but this code reads probability and
target fields only when `split` is `validation` (or `val`) and counts all
other records as ignored. Each policy reports expected GRACE/LLM calls under
the explicit assumption of one LLM call for every record routed to GRACE, plus
95% Wilson confidence intervals for its two skip rates.

## Candidate policies

The sweep writes these candidate policies:

| Policy ID | Constraint on validation | Purpose |
| --- | --- | --- |
| `strict_zero_missed` | 0 vulnerable records skipped | Baseline safety policy. |
| `at_most_1_missed` | <= 1 vulnerable record skipped | Small, explicit risk budget. |
| `at_most_0_5pct_vulnerable` | <= 0.5% vulnerable skip rate | Percentage budget. |
| `target_10pct_skip` | >= 10% records skipped | Shows the safety cost of a cost target. |
| `target_25pct_skip` | >= 25% records skipped | Same, at a larger target. |

`target_*` candidates are descriptive only. Do not freeze one merely because
it saves calls; first inspect its vulnerable-skip count/rate.

## Run locally

Set the successful Step 04 prefix in `.env.gcloud`:

```bash
STEP04_OUTPUT_URI=gs://grace-filter-grace-enhanced-2026/grace-filter/step_04/runs/20260930T015621Z
```

Then, from `GRACE-with-filters` in WSL:

```bash
source .env.gcloud
mkdir -p step_05_threshold_policy/input step_05_threshold_policy/output
gcloud storage cp \
  "$STEP04_OUTPUT_URI/predictions/prefilter_predictions.jsonl" \
  step_05_threshold_policy/input/prefilter_predictions.jsonl
gcloud storage cp \
  "$STEP04_OUTPUT_URI/models/prefilter_bundle.joblib" \
  step_05_threshold_policy/input/prefilter_bundle.joblib
gcloud storage cp \
  "$STEP04_OUTPUT_URI/reports/training_config.json" \
  step_05_threshold_policy/input/training_config.json

python3 step_05_threshold_policy/src/select_threshold_policy.py \
  --predictions step_05_threshold_policy/input/prefilter_predictions.jsonl \
  --output-dir step_05_threshold_policy/output/validation_sweep
```

Read `output/validation_sweep/reports/threshold_sweep.csv`. When a policy is
accepted, freeze it by re-running with its policy ID:

```bash
python3 step_05_threshold_policy/src/select_threshold_policy.py \
  --predictions step_05_threshold_policy/input/prefilter_predictions.jsonl \
  --output-dir step_05_threshold_policy/output/validation_sweep \
  --freeze-policy at_most_1_missed \
  --prefilter-bundle step_05_threshold_policy/input/prefilter_bundle.joblib \
  --training-config step_05_threshold_policy/input/training_config.json \
  --overwrite
```

This writes `routing_policy.json` with hashes for the source predictions,
model bundle, and training configuration. `target_*` policies cannot be
frozen unless `--allow-unsafe-cost-policy` is supplied explicitly. Record the
policy ID and SHA-256 in the next GRACE run. Do not choose a policy after
examining test metrics.
