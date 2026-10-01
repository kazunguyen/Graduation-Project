# GRACE with Filters

This directory contains the next GRACE improvement: a calibrated cascade that decides when GRACE needs to run and how much to trust its output.

## Goal

The system has two complementary learned components:

```text
code features
  -> prefilter: P(vulnerable)
      -> very low risk: return non-vulnerable without an LLM call
      -> otherwise: run GRACE
          -> reliability model: P(GRACE prediction is correct)
              -> keep, flip, or send an ambiguous case to a verifier
```

The prefilter reduces downstream LLM calls. The reliability model is a post-GRACE error detector; it is not expected to reduce calls by itself.

## Data protocol

Historical V1/V2 test outputs are reference artifacts only. They must not be used to fit features, calibrators, thresholds, or reliability labels because they have already been used for reporting. New training records for the reliability model must use out-of-fold GRACE predictions:

```text
outer train -> K folds
for each held-out fold:
  build retrieval pool from the other folds
  run GRACE for the held-out fold
  save prediction, retrieval metadata, and LLM metadata
train reliability model on the combined out-of-fold records
use validation to select calibration and thresholds
use the untouched outer test set only once for final evaluation
```

## Layout

| Directory | Purpose |
| --- | --- |
| `configs/` | Dataset, split, model, and routing configurations. |
| `data/source/` | Immutable source datasets. |
| `data/processed/` | Imported V1/V2 processed records; historical only until a new manifest is made. |
| `data/splits/` | Versioned split manifests and fold assignments. |
| `data/predictions/historical/` | Existing prediction CSVs; do not tune on these. |
| `data/llm_cache/` | Reusable historical LLM caches when their provenance is known. |
| `features/` | Imported embeddings, CPG, SimSBT, retrieval artifacts, and future canonical feature store. |
| `pipelines/src/` | Reusable Python modules: manifests, feature extraction, routing, calibration, and evaluation. |
| `pipelines/scripts/` | Explicit commands for data preparation, OOF GRACE generation, training, and batch inference. |
| `pipelines/notebooks/` | Exploratory notebooks only; production logic belongs in `src/`. |
| `models/` | Versioned prefilter, reliability, and calibration artifacts. |
| `evaluation/retrieval/` | Historical and future security-retrieval traces. |
| `evaluation/runs/` | Immutable per-run metrics, predictions, and routing logs. |
| `evaluation/reports/` | Human-readable experiment reports. |
| `docs/` | Design notes and the integration contract for the Hiếu verifier. |

## Routing policy

The first safe implementation is intentionally conservative:

```text
prefilter probability <= tau_skip  -> non-vulnerable
otherwise                           -> GRACE
reliability c >= tau_keep           -> accept GRACE
reliability c <= tau_flip           -> flip GRACE only if validation supports it
otherwise                           -> verifier or review
```

All thresholds are chosen on validation data and frozen before test evaluation. Start with no direct high-risk prefilter branch; enable it only after its false-positive cost is measured.

## Implemented steps

1. Step 01 creates the duplicate-safe split manifest.
2. Step 02 audits/reuses historical feature caches.
3. Step 03 materializes canonical BGE and SimSBT features.
4. Step 04 trains, calibrates, and freezes the conservative pre-filter routing threshold. See `step_04_prefilter_training/README.md`.
5. Step 05 performs the validation-only threshold sweep and freezes one routing policy before GRACE is invoked. See `step_05_threshold_policy/README.md`.
6. Step 06 freezes GRACE V2 CoT + GraphVerb (without prompt optimization), its trace schema, cache key, and OOF work manifest. See `step_06_grace_contract/README.md`.
7. Step 07 runs five-fold OOF GRACE V2 with a held-out retrieval pool for every code hash. See `step_07_oof_grace/README.md`.

## Imported artifacts

Only caches and outputs that are useful for reproducibility or feature extraction are copied here. The source V1/V2 folders remain the provenance of record; copied files preserve their origin in their filenames.

The independent security-aware/contrastive pipeline described for Hiếu is not currently present in the tracked repository. Its source must be added before the verifier integration phase.
