"""LAVE (P_post) - PQVE (P_pre): delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

Report Section 6 pair 'P_post − P_pre' and Section 7 RQ4.
Run (WSL, from the repository root):
    python evaluating/lave_vs_pqve.py [--report-docx REPORT.docx] [--output-dir DIR]
Writes <output-dir>/lave_vs_pqve.json (default evaluating/results/pen1/).
"""
import sys

from common import Comparison, run

SPEC = Comparison(
    name="lave_vs_pqve",
    title="LAVE (P_post) - PQVE (P_pre)",
    a=('step7', 'P_post'),
    b=('step7', 'P_pre'),
    s6='P_post − P_pre',
    s7='P_pre',
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
