"""LAVE without the 102 interaction products (47 columns) - PQVE (P_pre): delta AP, AUROC, MCC.

The contribution of the 10 LLM scores and 3 prompt signals alone, without the interaction matrix.
Run (WSL, from the repository root):
    python LAVE_Ablations/evaluate_no_interactions_vs_pqve.py [--step7-dir DIR] [--step8-dir DIR] [--output-dir DIR]
Writes <output-dir>/no_interactions_vs_pqve.json (default LAVE_Ablations/results/pen1/).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evaluating"))

from common import Comparison, run

SPEC = Comparison(
    name="no_interactions_vs_pqve",
    title="LAVE without the 102 interaction products (47 columns) - PQVE (P_pre)",
    a=('step8', 'ABL_no_interaction_products'),
    b=('pqve', 'P_pre'),
    step8_dir="LAVE_Ablations/output/pen1",
    results_dir="LAVE_Ablations/results/pen1",
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
