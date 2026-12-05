# LAVE_vs_SUP

[Tiếng Việt](README.md) | **English**

[Root README](../README.en.md) · [Complementarity](../Complementarity/README.en.md) · [Evaluation](../evaluating/README.en.md)

Side analysis of the supervised classifier SUP-LR (root README, Part IX). The scripts only read locked scores and retrain no model. Run in WSL (Ubuntu 24.04) from the repository root, in the same environment as [LAVE](../LAVE/README.en.md), after Parts II–IV and Part VIII of the root README (they need the SUP anchors of [Complementarity](../Complementarity/README.en.md)).

| Script | Task |
|---|---|
| `lave_vs_sup.py` | ΔAP, ΔAUROC and ΔMCC of LAVE − SUP-LR and LAVE − SUP-MLP (seeds 42, 43, 44), with a 95% CI from the paired group bootstrap of `evaluating/common.py` (5,000 draws, seed 20261117). Checks the SHA-256 of the locked prediction files before reading test labels. |
| `why_sup_beats_b2.py` | Diagnoses why SUP-LR beats B2 on test: AUROC of B2, SUP-LR and two label-free shortcut predictors (label of the retrieved donor, positive rate of the commit in train), AUROC split by whether the commit appears in train (Devign only), by project, and the rank correlation between the two score vectors. |
| `embedding_geometry.py` | Whether the frozen CodeT5 geometry already groups the Devign functions of the same commit (cosine nearest neighbour in train, no labels used for the geometry). |
| `reveal_source_check.py` | The matching analysis on ReVeal by `source_id`, which is the group (file) used in the bootstrap. |

## Run

```bash
source ~/venv-lave/bin/activate
python LAVE_vs_SUP/lave_vs_sup.py
python LAVE_vs_SUP/why_sup_beats_b2.py
python LAVE_vs_SUP/embedding_geometry.py
python LAVE_vs_SUP/reveal_source_check.py
```

- **Output:** [results/lave_vs_sup.json](results/lave_vs_sup.json), [results/summary.md](results/summary.md) and [results/why_sup_beats_b2.json](results/why_sup_beats_b2.json). The last two scripts only print their results.
- The SUP-LR − B2 numbers and the split by commit in Chapter 3 of the thesis come from `evaluating/model_comparison/sup_lr_vs_b2.py` and `sup_lr_vs_b2_by_commit.py`, not from this folder.
