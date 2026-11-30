"""LAVE - LAVE without the B2-nolabel score and the B2 - B2-nolabel signal: delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

Report table: additional analysis RQ2 (needs LAVE step 8).
Run (WSL, from the repository root):
    python evaluating/ablation_rq2_rq4/rq2_lave_vs_no_b2_nolabel.py [--report-docx REPORT.docx] [--output-dir DIR]
Writes <output-dir>/rq2_lave_vs_no_b2_nolabel.json (default evaluating/results/pen1/ablation_rq2_rq4/).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import Comparison, run

SPEC = Comparison(
    name="rq2_lave_vs_no_b2_nolabel",
    title="LAVE - LAVE without the B2-nolabel score and the B2 - B2-nolabel signal",
    a=('step7', 'P_post'),
    b=('step8', 'RQ2_no_B2_nolabel_cue'),
    section='ablation_rq2_rq4',
    row='P_post bỏ B2-nolabel + tín hiệu B2−B2-nolabel',
)

if __name__ == "__main__":
    sys.exit(run(SPEC))
