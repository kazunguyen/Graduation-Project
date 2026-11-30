r"""Step 8, RQ3 variant RQ3_B2_replaced_by_B2_nocpg: the B2 score is replaced by B2_nocpg.

B2_nocpg is the B2 prompt without the target CPG; the three B2-derived logit signals are recomputed from it.
Refits LAVE on validation with the step 6 recipe and writes label-free test predictions (see
step8_variant_common.py). Run (WSL, from the repository root):

    python LAVE/step8_rq3_b2_replaced_by_nocpg.py \
      --matrix-dir LAVE/output/matrices \
      --labels ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet \
      --step7-dir LAVE/output/test \
      --output-dir LAVE/output/rq23/RQ3_B2_replaced_by_B2_nocpg
"""
import sys

from step8_variant_common import load_nocpg, replace_b2, run

VARIANT = "RQ3_B2_replaced_by_B2_nocpg"


def transform(Xv, Xt, names, ids_v, ids_t, nocpg_root, ds):
    nv, nv_src = load_nocpg(nocpg_root, ds, "validation", ids_v)
    nt, nt_src = load_nocpg(nocpg_root, ds, "test", ids_t)
    return replace_b2(Xv, names, nv), replace_b2(Xt, names, nt), {"B2_nocpg_validation": nv_src, "B2_nocpg_test": nt_src}


if __name__ == "__main__":
    sys.exit(run(VARIANT, __doc__.splitlines()[0], transform, needs_nocpg=True))
