# Evaluation on the test split

[Tiếng Việt](README.md) | **English**

[Root README](../README.en.md) · [LAVE](../LAVE/README.en.md) · [PQVE](../PQVE/README.en.md)

Each script compares a pair of models A and B on the test split of Devign and ReVeal, and writes Δ(A, B) = M(A) − M(B) for AP, AUROC and MCC with a 95% CI.

```
evaluating/
├── common.py            # shared code
├── summarize.py         # gathers results into summary.md for each folder
├── export_benchmark.py  # gathers every evaluation of a configuration into benchmark.json
├── run_all.sh           # runs everything (or a chosen folder / configuration)
├── model_comparison/    # pairwise comparisons of P_post, P_pre, B2, B0 and SUP-LR (9 scripts)
├── ablation_rq2_rq4/    # LAVE against the component-removal variants and PQVE (5 scripts)
└── results/pen1/{model_comparison,ablation_rq2_rq4}/   # one JSON per comparison, logs/, summary.md
```

## Files

### `model_comparison/`

| Script | Comparison (A − B) |
|---|---|
| `lave_vs_pqve.py` | LAVE (P_post) − PQVE (P_pre) |
| `lave_vs_b2.py` | LAVE − B2 |
| `lave_vs_b0.py` | LAVE − B0 |
| `pqve_vs_b2.py` | PQVE − B2 |
| `pqve_vs_b0.py` | PQVE − B0 |
| `b2_vs_b0.py` | B2 − B0 |
| `sup_lr_vs_b2.py` | SUP-LR − B2 |
| `lave_vs_sup_lr.py` | LAVE − SUP-LR |
| `sup_lr_vs_b2_by_commit.py` | SUP-LR − B2 on Devign, splitting the test functions whose commit appears in train from the others (run separately, not part of `run_all.sh`. ReVeal has no `commit_id`, so it cannot be checked) |

### `ablation_rq2_rq4/`

| Script | Comparison (A − B) |
|---|---|
| `rq2_lave_vs_no_b2_flip.py` | LAVE − LAVE without B2-flip and the B2 − B2-flip signal |
| `rq2_lave_vs_no_b2_nolabel.py` | LAVE − LAVE without B2-nolabel and the B2 − B2-nolabel signal |
| `rq2_lave_vs_no_b2_rand.py` | LAVE − LAVE without the B2-rand mean |
| `rq3_lave_vs_b2_nocpg.py` | LAVE − LAVE with B2 replaced by B2_nocpg |
| `rq4_lave_vs_pqve.py` | LAVE − PQVE |

## Run (WSL, from the repository root)

- **Input:** `LAVE/output/test` (`--step7-dir`) and `LAVE/output/rq23` (`--step8-dir`) from [LAVE Steps 7 and 8](../LAVE/README.en.md), `PQVE/output/test` (`--pqve-dir`) and `PQVE/output/model/pqve_weights.npz` (`--pqve-weights`) from [PQVE](../PQVE/README.en.md), and `inputs.parquet`.

```bash
source ~/venv-lave/bin/activate
python evaluating/model_comparison/lave_vs_pqve.py     # one comparison
bash evaluating/run_all.sh pen1                        # everything, pen1 configuration
bash evaluating/run_all.sh model_comparison pen1       # model_comparison folder only
bash evaluating/run_all.sh ablation_rq2_rq4 pen1       # ablation_rq2_rq4 folder only
python evaluating/export_benchmark.py --config pen1    # gathers into benchmark.json
```

- **Output:** `evaluating/results/pen1/<folder>/<name>.json` (one per comparison), `summary.md`, and `evaluating/results/pen1/benchmark.json` (all of them).
- **Option:** `--report-docx FILE.docx` checks every value against the tables of the report file.
