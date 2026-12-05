# Complementarity

[Tiếng Việt](README.md) | **English**

[Root README](../README.en.md) · [LAVE](../LAVE/README.en.md) · [PQVE](../PQVE/README.en.md)

Supervised anchors and the added value of the LLM: SUP-LR, SUP-MLP and SUP-METRIC (3 seeds) against B2, PQVE and PQVE-B2, the repair–harm table and routing under an LLM call budget, and cost. Run in WSL (Ubuntu 24.04) from the repository root, in the same environment as [LAVE](../LAVE/README.en.md). Every output folder must be new or empty.

| File | Task |
|---|---|
| `step1_train_anchors.py` | Trains SUP-LR, SUP-MLP and SUP-METRIC on the donor bank, chooses the thresholds on validation and scores test (without reading test labels) |
| `step2_fit_pqve_b2.py` | Fits PQVE (34 SRC-34 columns) and PQVE-B2 (34 columns + 4 columns from the B2 score) with the PQVE recipe and scores test |
| `step3_evaluate.py` | H5.1, H5.2, the repair–harm table (constant and random experts), 5/10/25% routing (H5.3) and cost. Reads test labels only after checking the SHA-256 of the two locks |
| `summarize.py` | Gathers the results into `results/summary.md` |
| `run_all.sh` | Runs all four steps |

## Run

- **Input:**
  - `LAVE/input/sup_inputs/` ([LAVE](../LAVE/README.en.md) Step 1, `--prepare-only` is enough) and the freeze `GRACE/output/research_freeze_20261101/`.
  - `PQVE/output/matrices`, `PQVE/output/test`, `PQVE/output/model/pqve_weights.npz` ([PQVE](../PQVE/README.en.md)).
  - `GRACE/benchmarking/output/benchmark_results.json`, `GRACE/benchmarking/thresholds.json`, `GRACE/history/` (B2 run times) and `inputs.parquet`.

```bash
source ~/venv-lave/bin/activate
bash Complementarity/run_all.sh
```

A full run takes about 50 minutes (SUP-MLP about 25 minutes, `step3_evaluate.py` about 20 minutes).

- **Output:**
  - `Complementarity/output/anchors/`: `anchor_scores.csv`, `anchor_summary.json`, `score_lock.json`.
  - `Complementarity/output/pqve_b2/`: `pqve_b2_scores.csv`, `pqve_b2_summary.json`, `score_lock.json`.
  - `Complementarity/results/`: `anchors_vs_b2.json`, `pqve_b2.json`, `repair_harm.json`, `routing.json`, `cost.json`, `summary.md`.

### Recompute the tables from the saved scores

The scores of steps 1 and 2 are already in `Complementarity/output/`, so only the evaluation needs to run again (no CodeT5 cache, no retraining, about 20 minutes). It needs `inputs.parquet` (test labels), `PQVE/output/matrices`, `GRACE/benchmarking/` and `Complementarity/output/`:

```bash
python Complementarity/step3_evaluate.py --output-dir Complementarity/results_rerun
python Complementarity/summarize.py --results-dir Complementarity/results_rerun
```

## Results

- **Files:** [results/summary.md](results/summary.md) (complete: three base classifiers, three budgets, cost) and the JSON files of the same folder.
- **Test split.** Each model at its own threshold (MCC maximum on validation or on OOF validation), B2 at the locked threshold of `thresholds.json`. Δ = M(A) − M(B), 95% CI from a paired group bootstrap (5,000 draws, seed 20261117).

Supervised anchors against B2 (seed 42):

| Dataset | Comparison (A − B) | AUROC(A) | MCC(A) | ΔAUROC [95% CI] | ΔMCC [95% CI] |
|---|---|---|---|---|---|
| devign | SUP-LR − B2 | 0.6563 | 0.2022 | +0.1258 [+0.0867; +0.1672] | +0.1425 [+0.0787; +0.2102] |
| devign | SUP-MLP − B2 | 0.6618 | 0.2314 | +0.1313 [+0.0927; +0.1725] | +0.1717 [+0.1098; +0.2326] |
| devign | SUP-METRIC − B2 | 0.5670 | 0.1285 | +0.0365 [+0.0041; +0.0693] | +0.0688 [+0.0135; +0.1256] |
| reveal | SUP-LR − B2 | 0.7433 | 0.2396 | +0.1771 [+0.1220; +0.2317] | +0.1752 [+0.1077; +0.2414] |
| reveal | SUP-MLP − B2 | 0.7679 | 0.2896 | +0.2017 [+0.1457; +0.2572] | +0.2251 [+0.1452; +0.3022] |
| reveal | SUP-METRIC − B2 | 0.6726 | 0.1597 | +0.1065 [+0.0555; +0.1557] | +0.0953 [+0.0301; +0.1603] |

H5.1:

| Dataset | ΔMCC(SUP-LR − B2) | AUROC(SUP-LR) | ΔMCC ≥ 0.15 and CI above 0 | AUROC ≥ 0.68 |
|---|---|---|---|---|
| devign | +0.1425 | 0.6563 | not met | not met |
| reveal | +0.1752 | 0.7433 | met | met |

PQVE-B2 − PQVE:

| Dataset | MCC(PQVE) | MCC(PQVE-B2) | ΔAUROC [95% CI] | ΔMCC [95% CI] | Conclusion (δ = 0.02) | H5.2 | ΔMCC at the common PQVE threshold |
|---|---|---|---|---|---|---|---|
| devign | 0.2813 | 0.2837 | +0.0011 [−0.0003; +0.0025] | +0.0025 [−0.0110; +0.0168] | benefit ≥ δ ruled out | met | +0.0135 [+0.0013; +0.0255] |
| reveal | 0.3368 | 0.3371 | −0.0008 [−0.0049; +0.0032] | +0.0003 [−0.0164; +0.0151] | benefit ≥ δ ruled out | met | +0.0013 [−0.0105; +0.0112] |

Repair–harm and routing at a 10% budget (the base classifier SUP-GATE is the `p_gate` column, column 6 of SRC-34, and the expert is B2 at its locked threshold):

| Dataset | B2 repairs / harms | Random expert repairs | ΔBA(benefit − random) | ΔBA(benefit − confidence) | ΔMCC(benefit − confidence) | H5.3 criteria met |
|---|---|---|---|---|---|---|
| devign | 453 / 810 | 486.3 (q95 508.4) | +0.0187 [+0.0102; +0.0270] | +0.0080 [−0.0022; +0.0184] | +0.0163 [−0.0043; +0.0370] | 2/4 |
| reveal | 121 / 1011 | 150.9 (q95 162.5) | −0.0292 [−0.0522; −0.0085] | −0.0471 [−0.0792; −0.0178] | −0.0410 [−0.0911; +0.0075] | 4/4 |

Cost for 1,000 test samples: B2 takes 6,875 GPU seconds (Devign) and 6,103 GPU seconds (ReVeal). SUP-LR, SUP-MLP and SUP-METRIC predict in at most 0.30 CPU seconds (excluding the CodeT5 embeddings and the 26 static code metrics), and train in 9–329 CPU seconds. Details are in `results/summary.md`.
