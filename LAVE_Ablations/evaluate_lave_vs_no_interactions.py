"""LAVE (P_post, 149 columns) - LAVE without the 102 interaction products (47 columns): delta AP, AUROC, MCC.

The contribution of the interaction matrix alone, with a 95% paired group-bootstrap CI.
Run (WSL, from the repository root):
    python LAVE_Ablations/evaluate_lave_vs_no_interactions.py [--step7-dir DIR] [--step8-dir DIR] [--output-dir DIR]
Writes <output-dir>/lave_vs_no_interactions.json (default LAVE_Ablations/results/pen1/).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evaluating"))

from common import Comparison, run

SPEC = Comparison(
    name="lave_vs_no_interactions",
    title="LAVE (149 columns) - LAVE without the 102 interaction products (47 columns)",
    a=('step7', 'P_post'),
    b=('step8', 'ABL_no_interaction_products'),
    step8_dir="LAVE_Ablations/output/pen1",
    results_dir="LAVE_Ablations/results/pen1",
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
