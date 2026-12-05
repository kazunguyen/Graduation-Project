# LAVE_Ablations

[Tiếng Việt](README.md) | **English**

[Root README](../README.en.md) · [LAVE](../LAVE/README.en.md) · [Evaluation](../evaluating/README.en.md)

Control model LAVE without the 102 interaction products (47-column model). Run in WSL (Ubuntu 24.04) from the repository root, in the same environment as [LAVE](../LAVE/README.en.md). Every output folder must be new or empty.

| File | Task |
|---|---|
| `step1_score_no_interactions.py` | Fits the 47-column model on validation and scores test (without reading test labels) |
| `evaluate_lave_vs_no_interactions.py` | Δ(LAVE 149 columns, LAVE 47 columns) |
| `evaluate_no_interactions_vs_pqve.py` | Δ(LAVE 47 columns, PQVE) |
| `export_benchmark.py` | Gathers the results into `benchmark.json` |
| `run_all.sh` | Runs everything for the pen1 and/or pen10 configuration |

## Run

- **Input:** `LAVE/output/matrices` and `LAVE/output/test` ([LAVE](../LAVE/README.en.md) Steps 4 and 7), `PQVE/output/test` and `PQVE/output/model/pqve_weights.npz` ([PQVE](../PQVE/README.en.md)), and `inputs.parquet`.

```bash
source ~/venv-lave/bin/activate
bash LAVE_Ablations/run_all.sh pen1        # pen10: uses LAVE/output/test_pen10
```

- **Output:** `LAVE_Ablations/output/<configuration>/ABL_no_interaction_products/` (`frozen_predictions.csv`, `score_lock.json`) and `LAVE_Ablations/results/<configuration>/` (`lave_vs_no_interactions.json`, `no_interactions_vs_pqve.json`, `benchmark.json`).
