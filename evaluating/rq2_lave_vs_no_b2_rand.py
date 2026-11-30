"""LAVE - LAVE without the mean B2-rand score: delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

Report Section 7, RQ2 (needs LAVE step 8).
Run (WSL, from the repository root):
    python evaluating/rq2_lave_vs_no_b2_rand.py [--report-docx REPORT.docx] [--output-dir DIR]
Writes <output-dir>/rq2_lave_vs_no_b2_rand.json (default evaluating/results/pen1/).
"""
import sys

from common import Comparison, run

SPEC = Comparison(
    name="rq2_lave_vs_no_b2_rand",
    title="LAVE - LAVE without the mean B2-rand score",
    a=('step7', 'P_post'),
    b=('step8', 'RQ2_no_B2_rand_mean'),
    s6=None,
    s7='P_post bỏ điểm trung bình B2-rand',
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
