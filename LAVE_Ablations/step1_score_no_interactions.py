r"""LAVE without the 102 interaction products (47-column model): label-free test scoring.

Isolates the contribution of the interaction matrix. The model is LAVE (LAVE/step6_train_lave.py) restricted to
its 47 main-effect columns (34 SRC-34 + 10 LLM scores + 3 prompt signals) and nothing else changes: same
validation rows, same grouped 3-fold CV (same seed), same C grid and AP-OOF selection rule (ties to the smaller
C), same fold-local scaling, same MM solver, one final fit on all validation rows. The step 7 frozen predictions
are only used to link the lock to the LAVE run they are compared with. No test label is read; AP / AUROC / MCC and
the deltas are computed by evaluate_*.py.

Run (WSL, from the repository root):

    python LAVE_Ablations/step1_score_no_interactions.py \
      --matrix-dir LAVE/output/matrices \
      --labels GRACE/output/frozen_inputs/inputs.parquet \
      --step7-dir LAVE/output/test \
      --output-dir LAVE_Ablations/output/pen1/ABL_no_interaction_products
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score
from sklearn.model_selection import StratifiedGroupKFold

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "LAVE"))
import step6_train_lave as s6  # noqa: E402

VARIANT = "ABL_no_interaction_products"
W = s6.RAW_W  # 47 main effects


def main_design(X, prep):
    """The first 47 design columns of LAVE: scaled SRC-34, LLM scores and signals (products dropped)."""
    return s6.design(X, prep)[:, :W]


def select_c(X, y, groups, seed):
    folds = list(StratifiedGroupKFold(3, shuffle=True, random_state=int(seed)).split(np.zeros(len(y)), y, groups))
    pen = np.ones(W)
    oof = {c: np.full(len(y), np.nan) for c in s6.CS}
    for k, (tr, va) in enumerate(folds):
        prep = s6.prepare(X[tr], 1.0)
        Ztr, Zva = main_design(X[tr], prep), main_design(X[va], prep)
        for c in s6.CS:
            theta, diag = s6.fit(Ztr, y[tr], c, pen)
            if not diag["converged"]:
                raise RuntimeError(f"fold {k} C={c}: MM fit did not converge ({diag})")
            oof[c][va] = np.column_stack([np.ones(len(Zva)), Zva]) @ theta
    ap = {c: float(average_precision_score(y, oof[c])) for c in s6.CS}
    best = max(s6.CS, key=lambda c: (ap[c], -c))
    return best, ap, s6.threshold(y, 1.0 / (1.0 + np.exp(-oof[best])))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--matrix-dir", type=Path, required=True, help="LAVE step 4 output")
    ap.add_argument("--labels", type=Path, required=True, help="frozen inputs.parquet (validation labels only are used)")
    ap.add_argument("--step7-dir", type=Path, required=True, help="LAVE step 7 output the lock is linked to")
    ap.add_argument("--cv-seed", type=int, default=s6.CV_SEED)
    ap.add_argument("--output-dir", type=Path, required=True, help="must be new or empty")
    args = ap.parse_args()
    for name in ("matrix_dir", "labels", "step7_dir", "output_dir"):
        setattr(args, name, getattr(args, name).resolve())
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if any(args.output_dir.iterdir()):
        raise FileExistsError(f"output directory must be empty: {args.output_dir}")

    lock7 = json.loads((args.step7_dir / "score_lock.json").read_text(encoding="utf-8"))
    p7 = args.step7_dir / "frozen_test_predictions.csv"
    if s6.sha256(p7) != lock7["predictions_sha256"]:
        raise RuntimeError("step 7 prediction hash mismatch")

    frames, locks = [], {}
    for ds in s6.DATASETS:
        ids_v, Xv, names, yv, gv, src = s6.load_validation(args.matrix_dir, args.labels, ds)
        C, ap_by_c, tau = select_c(Xv, yv, gv, args.cv_seed)
        prep = s6.prepare(Xv, 1.0)
        theta, diag = s6.fit(main_design(Xv, prep), yv, C, np.ones(W))
        if not diag["converged"]:
            raise RuntimeError(f"{ds}: final MM fit did not converge ({diag})")
        path = args.matrix_dir / f"{ds}_test_lave_raw47.npz"
        with np.load(path, allow_pickle=False) as z:
            ids_t, Xt = z["ids"].astype(str), np.asarray(z["X"], np.float64)
        order = np.argsort(ids_t, kind="stable")
        ids_t, Xt = ids_t[order], Xt[order]
        eta = np.column_stack([np.ones(len(Xt)), main_design(Xt, prep)]) @ theta
        frames.append(pd.DataFrame({"dataset": ds, "id": ids_t, VARIANT: 1.0 / (1.0 + np.exp(-eta))}))
        locks[ds] = {"selected_C": C, "threshold_MCC_from_OOF": tau, "OOF_AP_by_C": {str(c): v for c, v in ap_by_c.items()},
                     "iterations": diag["iterations"], "columns": W, "validation_sources": src,
                     "test_matrix_sha256": s6.sha256(path)}
        print(f"{ds}: {VARIANT} C={C}", flush=True)
    pred = pd.concat(frames, ignore_index=True)
    pred_path = args.output_dir / "frozen_predictions.csv"
    pred.to_csv(pred_path, index=False, float_format="%.17g")
    lock = {"phase": "scored_without_test_labels", "variant": VARIANT, "predictions_sha256": s6.sha256(pred_path),
            "step7_predictions_sha256": lock7["predictions_sha256"], "datasets": locks}
    (args.output_dir / "score_lock.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {pred_path} and score_lock.json (no test labels were read)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
