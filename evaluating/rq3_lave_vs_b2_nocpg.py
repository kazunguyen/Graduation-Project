"""LAVE - LAVE with B2 replaced by B2_nocpg: delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

Report Section 7, RQ3 (needs LAVE step 8).
Run (WSL, from the repository root):
    python evaluating/rq3_lave_vs_b2_nocpg.py [--report-docx REPORT.docx] [--output-dir DIR]
Writes <output-dir>/rq3_lave_vs_b2_nocpg.json (default evaluating/results/pen1/).
"""
import sys

from common import Comparison, run

SPEC = Comparison(
    name="rq3_lave_vs_b2_nocpg",
    title="LAVE - LAVE with B2 replaced by B2_nocpg",
    a=('step7', 'P_post'),
    b=('step8', 'RQ3_B2_replaced_by_B2_nocpg'),
    s6=None,
    s7='P_post thay B2 bằng B2_nocpg',
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
