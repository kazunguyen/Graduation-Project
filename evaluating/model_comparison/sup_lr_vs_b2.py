"""SUP-LR - B2: delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

SUP-LR is the logistic regression on frozen CodeT5 embeddings (column 1 of the LAVE SUP columns, fitted on the frozen
donor bank in LAVE step 1); its threshold is chosen on validation, B2 uses its locked threshold.
Run (WSL, from the repository root):
    python evaluating/model_comparison/sup_lr_vs_b2.py [--output-dir DIR]
Writes <output-dir>/sup_lr_vs_b2.json (default evaluating/results/pen1/model_comparison/).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import Comparison, run

SPEC = Comparison(
    name="sup_lr_vs_b2",
    title="SUP-LR - B2",
    a=('sup', 'SUP_LR'),
    b=('step7', 'B2'),
    section='model_comparison',
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
