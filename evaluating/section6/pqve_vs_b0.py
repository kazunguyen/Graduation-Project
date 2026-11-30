"""PQVE (P_pre) - B0: delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

Report Section 6 pair 'P_pre − B0'.
Run (WSL, from the repository root):
    python evaluating/section6/pqve_vs_b0.py [--report-docx REPORT.docx] [--output-dir DIR]
Writes <output-dir>/pqve_vs_b0.json (default evaluating/results/pen1/section6/).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import Comparison, run

SPEC = Comparison(
    name="pqve_vs_b0",
    title="PQVE (P_pre) - B0",
    a=('step7', 'P_pre'),
    b=('step7', 'B0'),
    s6='P_pre − B0',
    s7=None,
    section='section6',
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
