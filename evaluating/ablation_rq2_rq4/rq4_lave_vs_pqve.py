"""LAVE (P_post) - PQVE (P_pre): delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

Report table: additional analysis RQ4 (row 'P_pre': does the post-LLM LAVE beat the pre-LLM PQVE).
Run (WSL, from the repository root):
    python evaluating/ablation_rq2_rq4/rq4_lave_vs_pqve.py [--report-docx REPORT.docx] [--output-dir DIR]
Writes <output-dir>/rq4_lave_vs_pqve.json (default evaluating/results/pen1/ablation_rq2_rq4/).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import Comparison, run

SPEC = Comparison(
    name="rq4_lave_vs_pqve",
    title="LAVE (P_post) - PQVE (P_pre)",
    a=('step7', 'P_post'),
    b=('step7', 'P_pre'),
    section='ablation_rq2_rq4',
    row='P_pre',
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
