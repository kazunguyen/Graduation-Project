"""LAVE (P_post) - B0: delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

Report Section 6 pair 'P_post − B0'.
Run (WSL, from the repository root):
    python evaluating/lave_vs_b0.py [--report-docx REPORT.docx] [--output-dir DIR]
Writes <output-dir>/lave_vs_b0.json (default evaluating/results/pen1/).
"""
import sys

from common import Comparison, run

SPEC = Comparison(
    name="lave_vs_b0",
    title="LAVE (P_post) - B0",
    a=('step7', 'P_post'),
    b=('step7', 'B0'),
    s6='P_post − B0',
    s7=None,
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
