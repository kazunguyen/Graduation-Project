"""LAVE (P_post) - B0: delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

Report table: model comparison, row 'P_post − B0'.
Run (WSL, from the repository root):
    python evaluating/model_comparison/lave_vs_b0.py [--report-docx REPORT.docx] [--output-dir DIR]
Writes <output-dir>/lave_vs_b0.json (default evaluating/results/pen1/model_comparison/).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import Comparison, run

SPEC = Comparison(
    name="lave_vs_b0",
    title="LAVE (P_post) - B0",
    a=('step7', 'P_post'),
    b=('step7', 'B0'),
    section='model_comparison',
    row='P_post − B0',
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
