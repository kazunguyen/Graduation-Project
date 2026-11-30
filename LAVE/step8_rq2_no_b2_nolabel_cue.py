r"""Step 8, RQ2 variant RQ2_no_B2_nolabel_cue: the B2-nolabel score and the B2 - B2-nolabel signal are replaced by their validation mean.

A column set to its validation mean is constant, so after fold-local scaling it and its 34 interaction
products are exactly zero. Refits LAVE on validation with the step 6 recipe and writes label-free test
predictions (see step8_variant_common.py). Run (WSL, from the repository root):

    python LAVE/step8_rq2_no_b2_nolabel_cue.py \
      --matrix-dir LAVE/output/matrices \
      --labels ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet \
      --step7-dir LAVE/output/test \
      --output-dir LAVE/output/rq23/RQ2_no_B2_nolabel_cue
"""
import sys

from step8_variant_common import run

VARIANT = "RQ2_no_B2_nolabel_cue"
DROPPED = ('B2-nolabel', 'B2_minus_nolabel_logodds')


def transform(Xv, Xt, names, ids_v, ids_t, nocpg_root, ds):
    cols = [names.index(c) for c in DROPPED]
    mu = Xv[:, cols].mean(axis=0)
    A, B = Xv.copy(), Xt.copy()
    A[:, cols], B[:, cols] = mu, mu
    return A, B, {"replaced_by_validation_mean": list(DROPPED)}


if __name__ == "__main__":
    sys.exit(run(VARIANT, __doc__.splitlines()[0], transform))
