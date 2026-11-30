"""LAVE - LAVE without the mean B2-rand score: delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

Report table: additional analysis RQ2 (needs LAVE step 8).
Run (WSL, from the repository root):
    python evaluating/ablation_rq2_rq4/rq2_lave_vs_no_b2_rand.py [--report-docx REPORT.docx] [--output-dir DIR]
Writes <output-dir>/rq2_lave_vs_no_b2_rand.json (default evaluating/results/pen1/ablation_rq2_rq4/).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import Comparison, run

SPEC = Comparison(
    name="rq2_lave_vs_no_b2_rand",
    title="LAVE - LAVE without the mean B2-rand score",
    a=('step7', 'P_post'),
    b=('step8', 'RQ2_no_B2_rand_mean'),
    section='ablation_rq2_rq4',
    row='P_post bỏ điểm trung bình B2-rand',
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
