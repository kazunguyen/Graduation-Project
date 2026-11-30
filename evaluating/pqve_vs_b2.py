"""PQVE (P_pre) - B2: delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

Report Section 6 pair 'P_pre − B2'.
Run (WSL, from the repository root):
    python evaluating/pqve_vs_b2.py [--report-docx REPORT.docx] [--output-dir DIR]
Writes <output-dir>/pqve_vs_b2.json (default evaluating/results/pen1/).
"""
import sys

from common import Comparison, run

SPEC = Comparison(
    name="pqve_vs_b2",
    title="PQVE (P_pre) - B2",
    a=('step7', 'P_pre'),
    b=('step7', 'B2'),
    s6='P_pre − B2',
    s7=None,
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
