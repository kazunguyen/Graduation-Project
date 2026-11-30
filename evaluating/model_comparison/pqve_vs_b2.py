"""PQVE (P_pre) - B2: delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

Report table: model comparison, row 'P_pre − B2'.
Run (WSL, from the repository root):
    python evaluating/model_comparison/pqve_vs_b2.py [--report-docx REPORT.docx] [--output-dir DIR]
Writes <output-dir>/pqve_vs_b2.json (default evaluating/results/pen1/model_comparison/).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import Comparison, run

SPEC = Comparison(
    name="pqve_vs_b2",
    title="PQVE (P_pre) - B2",
    a=('step7', 'P_pre'),
    b=('step7', 'B2'),
    section='model_comparison',
    row='P_pre − B2',
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
