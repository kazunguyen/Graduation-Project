# Step 04 - Train and calibrate the pre-filter

Step 04 trains the classifier before GRACE. It estimates `P(vulnerable | code)`
from features available before an LLM call: Step 03 BGE-Code vectors, Step 02
static counts, and Step 03 SimSBT sequences.

CPG, retrieval features, GRACE output, and LLM metadata are excluded because
they are only available after routing and would invalidate the cost-saving
prefilter.

## Protocol

The scaler, SimSBT vocabulary, and base model fit **only** the `train` split.
On `val`, the script compares uncalibrated, Platt/sigmoid, and isotonic
probabilities using Brier score, then freezes the best one. It chooses
`tau_skip` on validation and reports the untouched test set exactly once.

The default routing policy is deliberately conservative: it selects the
largest threshold that skips zero vulnerable validation records. Every other
record is sent to GRACE. `--max-skipped-vulnerabilities` relaxes that policy
only when explicitly set to a positive value.

## Inputs and output

The local command needs the immutable Step 03 `feature_index.jsonl` and the
three artifacts `bge_vectors.npy`, `simsbt.jsonl`, and `manifest_order.jsonl`.
The Vertex runner downloads these directly from GCS, so there is no need to
copy the 465 MiB Step 03 output into this directory.

| Output | Purpose |
| --- | --- |
| `models/prefilter_bundle.joblib` | Fitted vectorizer/scalers, probability model, and frozen `tau_skip`. |
| `reports/validation_selection.json` | Calibration comparison and routing choice. |
| `reports/test_metrics.json` | Final predictive and routing metrics. |
| `predictions/prefilter_predictions.jsonl` | Per-record probability and route decision. |

## Local command

```powershell
py -3 -m pip install -r step_04_prefilter_training/requirements.txt
py -3 step_04_prefilter_training/src/train_prefilter.py `
  --feature-index step_03_prefilter_features/input/devign/feature_index.jsonl `
  --artifacts-dir path/to/step03/artifacts `
  --output-dir step_04_prefilter_training/output/devign_run
```
