"""LAVE (P_post) - PQVE (P_pre): delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

Report table: model comparison, row 'P_post − P_pre'.
Run (WSL, from the repository root):
    python evaluating/model_comparison/lave_vs_pqve.py [--report-docx REPORT.docx] [--output-dir DIR]
Writes <output-dir>/lave_vs_pqve.json (default evaluating/results/pen1/model_comparison/).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import Comparison, run

SPEC = Comparison(
    name="lave_vs_pqve",
    title="LAVE (P_post) - PQVE (P_pre)",
    a=('step7', 'P_post'),
    b=('step7', 'P_pre'),
    section='model_comparison',
    row='P_post − P_pre',
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
