"""Step 7: score the test split with the trained LAVE and the PQVE / B2 / B0 reference models, without test labels.

PQVE (P_pre: StandardScaler + L2 logistic regression on the 34 SRC-34 columns, C by pooled grouped 3-fold
OOF AP, MCC threshold from the OOF predictions) is fitted on the validation split; LAVE (P_post) is the
weights file from step 6; B2 and B0 test scores come from the benchmark JSON. The predictions are written to
a CSV and hashed in score_lock.json, together with the locked PQVE C and threshold.

No test label or group is read here. AP / AUROC / MCC, the paired bootstrap deltas and the comparison with
the report are computed from these frozen predictions by the scripts in evaluating/.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, matthews_corrcoef
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step6_train_lave as s6  # noqa: E402  (shared loader/constants)

DATASETS = ("devign", "reveal")


def sha256(path: Path) -> str:
    return s6.sha256(path)


def threshold(y, p):
    ts = np.arange(0.01, 1, 0.01)
    return float(max(ts, key=lambda t: (matthews_corrcoef(y, p >= t), -abs(t - 0.5), -t)))


def fit_pqve(X, y, groups, seed):
    """P_pre: grouped-OOF C (ties to smaller C), OOF MCC threshold, final fit on all validation rows."""
    def est(c):
        return make_pipeline(StandardScaler(), LogisticRegression(C=float(c), solver="lbfgs", max_iter=3000, penalty="l2"))
    folds = list(StratifiedGroupKFold(3, shuffle=True, random_state=int(seed)).split(np.zeros(len(y)), y, groups))
    oof = {c: np.full(len(y), np.nan) for c in s6.CS}
    for tr, va in folds:
        for c in s6.CS:
            oof[c][va] = est(c).fit(X[tr], y[tr]).predict_proba(X[va])[:, 1]
    ap = {c: float(average_precision_score(y, oof[c])) for c in s6.CS}
    chosen = max(s6.CS, key=lambda c: (ap[c], -c))
    return {"C": chosen, "tau": threshold(y, oof[chosen]), "model": est(chosen).fit(X, y), "AP_by_C": ap}


def lave_scores(weights, ds, X):
    h = (X[:, :s6.BASE_W] - weights[f"{ds}_h3_mean"]) / weights[f"{ds}_h3_scale"]
    f = (X[:, s6.BASE_W:s6.BASE_W + s6.FAMILY_W] - weights[f"{ds}_family_mean"]) / weights[f"{ds}_family_scale"]
    s = (X[:, s6.BASE_W + s6.FAMILY_W:] - weights[f"{ds}_signal_mean"]) / weights[f"{ds}_signal_scale"]
    inter = (np.einsum("ni,nj->nij", h, s).reshape(len(X), s6.INTER_W) - weights[f"{ds}_interaction_mean"]) \
        / weights[f"{ds}_interaction_scale"]
    z = np.column_stack([h, f, s, inter])
    eta = weights[f"{ds}_intercept"][0] + z @ weights[f"{ds}_coef"]
    return 1.0 / (1.0 + np.exp(-eta))


def benchmark_scores(bench, arm, ds, ids):
    entries = [e for e in bench["arms"][arm] if e["dataset"] == ds and e["split"] == "test" and int(e["seed"]) == 42]
    if len(entries) != 1:
        raise ValueError(f"expected one benchmark entry for {arm}/{ds}/test/42")
    table = {str(r["id"]): float(r["score"]) for r in entries[0]["predictions"]}
    if set(table) != set(ids):
        raise ValueError(f"{arm}/{ds}: benchmark IDs differ from the test matrix IDs")
    return np.array([table[i] for i in ids])


def score_phase(args, out: Path):
    bench = json.loads(args.benchmark_results.read_text(encoding="utf-8"))
    weights = np.load(args.weights, allow_pickle=False)
    frames, locks = [], {}
    for ds in DATASETS:
        ids_v, Xv, _, yv, gv, _ = s6.load_validation(args.matrix_dir, args.labels, ds)
        pre = fit_pqve(Xv[:, :s6.BASE_W], yv, gv, args.cv_seed)
        path = args.matrix_dir / f"{ds}_test_lave_raw47.npz"
        with np.load(path, allow_pickle=False) as z:
            ids, X = z["ids"].astype(str), np.asarray(z["X"], np.float64)
        order = np.argsort(ids, kind="stable")
        ids, X = ids[order], X[order]
        frames.append(pd.DataFrame({
            "dataset": ds, "id": ids,
            "P_pre": pre["model"].predict_proba(X[:, :s6.BASE_W])[:, 1],
            "P_post": lave_scores(weights, ds, X),
            "B2": benchmark_scores(bench, "B2", ds, ids), "B0": benchmark_scores(bench, "B0", ds, ids)}))
        locks[ds] = {"P_pre_C": pre["C"], "P_pre_tau": pre["tau"], "P_pre_AP_by_C": {str(k): v for k, v in pre["AP_by_C"].items()},
                     "P_post_C": float(weights[f"{ds}_C"]), "test_matrix_sha256": sha256(path)}
        print(f"{ds}: P_pre C={pre['C']} tau={pre['tau']:.2f}; P_post C={locks[ds]['P_post_C']}", flush=True)
    pred = pd.concat(frames, ignore_index=True)
    if {"label", "target_label", "group_id"} & set(pred.columns):
        raise AssertionError("labels entered the frozen predictions")
    pred_path = out / "frozen_test_predictions.csv"
    pred.to_csv(pred_path, index=False, float_format="%.17g")
    lock = {"phase": "scored_without_test_labels", "predictions_sha256": sha256(pred_path),
            "weights": s6.rel(args.weights), "weights_sha256": sha256(args.weights), "datasets": locks}
    (out / "score_lock.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    return pred_path, lock


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--weights", type=Path, required=True, help="step 6 lave_weights.npz")
    ap.add_argument("--matrix-dir", type=Path, required=True, help="step 4 output")
    ap.add_argument("--benchmark-results", type=Path, required=True)
    ap.add_argument("--labels", type=Path, required=True, help="frozen inputs.parquet (validation labels only are used)")
    ap.add_argument("--output-dir", type=Path, required=True, help="must be new or empty")
    ap.add_argument("--cv-seed", type=int, default=s6.CV_SEED)
    args = ap.parse_args()
    for name in ("weights", "matrix_dir", "benchmark_results", "labels", "output_dir"):
        setattr(args, name, getattr(args, name).resolve())
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if any(args.output_dir.iterdir()):
        raise FileExistsError(f"output directory must be empty: {args.output_dir}")
    pred_path, _ = score_phase(args, args.output_dir)
    print(f"Wrote {pred_path} and score_lock.json (no test labels were read)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
