"""B2 - B0: delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

Report Section 6 pair 'B2 − B0'.
Run (WSL, from the repository root):
    python evaluating/b2_vs_b0.py [--report-docx REPORT.docx] [--output-dir DIR]
Writes <output-dir>/b2_vs_b0.json (default evaluating/results/pen1/).
"""
import sys

from common import Comparison, run

SPEC = Comparison(
    name="b2_vs_b0",
    title="B2 - B0",
    a=('step7', 'B2'),
    b=('step7', 'B0'),
    s6='B2 − B0',
    s7=None,
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
