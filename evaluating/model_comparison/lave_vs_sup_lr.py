"""LAVE (P_post) - SUP-LR: delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

SUP-LR is the logistic regression on frozen CodeT5 embeddings (column 1 of the LAVE SUP columns, fitted on the frozen
donor bank in LAVE step 1); its threshold is chosen on validation, LAVE uses its own locked threshold.
Run (WSL, from the repository root):
    python evaluating/model_comparison/lave_vs_sup_lr.py [--output-dir DIR]
Writes <output-dir>/lave_vs_sup_lr.json (default evaluating/results/pen1/model_comparison/).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import Comparison, run

SPEC = Comparison(
    name="lave_vs_sup_lr",
    title="LAVE (P_post) - SUP-LR",
    a=('step7', 'P_post'),
    b=('sup', 'SUP_LR'),
    section='model_comparison',
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
