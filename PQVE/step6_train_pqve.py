"""Step 6 (PQVE): train P_pre on the validation split and export its weights.

Section 5.5 of the Ext20 report: StandardScaler + L2 logistic regression (L-BFGS) on the 34 SRC-34
columns. C is chosen from {0.001, 0.01, 0.05, 0.1, 1.0} by pooled grouped 3-fold OOF AP (ties go to the
smaller C). The shared MCC threshold is the one in 0.01..0.99 (step 0.01) that maximises MCC on those
OOF predictions (ties: closest to 0.5, then smaller). The model is then refit on all validation rows.
Only validation rows are read. One .npz file is written; its metadata is embedded under `metadata_json`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, matthews_corrcoef
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

DATASETS = ("devign", "reveal")
CS = (0.001, 0.01, 0.05, 0.1, 1.0)
CV_SEED = 20364123          # 20261123 + 100000 + 1000 * 3, shared with the LAVE run



def _rel(path) -> str:
    path, repo = Path(path).resolve(), Path(__file__).resolve().parents[1]
    try:
        return path.relative_to(repo).as_posix()
    except ValueError:
        return path.as_posix()

def sha(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def load_validation(matrix_dir: Path, labels_path: Path, ds: str):
    """34-column rows aligned (sorted by ID) with frozen validation labels and group IDs."""
    path = matrix_dir / f"{ds}_validation_pqve_34.npz"
    with np.load(path, allow_pickle=False) as z:
        ids, X, names = z["ids"].astype(str), np.asarray(z["X"], np.float64), z["feature_names"].astype(str)
    table = pd.read_parquet(labels_path, columns=["id", "dataset", "split", "target_label", "group_id"],
                            filters=[("split", "==", "validation"), ("dataset", "==", ds)])
    table["id"] = table["id"].astype(str)
    if X.shape != (len(ids), 34) or table["id"].duplicated().any() or table["group_id"].isna().any() \
            or set(table["id"]) != set(ids):
        raise ValueError(f"{ds}: matrix IDs do not match the frozen validation label table")
    table = table.set_index("id")
    order = np.argsort(ids, kind="stable")
    ids, X = ids[order], X[order]
    y = table.loc[ids, "target_label"].to_numpy(np.int8)
    g = table.loc[ids, "group_id"].astype(str).to_numpy()
    return ids, X, names, y, g, {"matrix": _rel(path), "matrix_sha256": sha(path),
                                 "labels_table": _rel(labels_path), "labels_sha256": sha(labels_path)}


def estimator(c):
    return make_pipeline(StandardScaler(),
                         LogisticRegression(C=float(c), solver="lbfgs", max_iter=3000, penalty="l2"))


def threshold(y, p):
    ts = np.arange(0.01, 1, 0.01)
    return float(max(ts, key=lambda t: (matthews_corrcoef(y, p >= t), -abs(t - 0.5), -t)))


def train_dataset(ds, matrix_dir, labels_path, seed):
    ids, X, names, y, g, src = load_validation(matrix_dir, labels_path, ds)
    folds = list(StratifiedGroupKFold(3, shuffle=True, random_state=int(seed)).split(np.zeros(len(y)), y, g))
    for tr, va in folds:
        if len(np.unique(y[tr])) < 2 or len(np.unique(y[va])) < 2 or set(g[tr]) & set(g[va]):
            raise ValueError("invalid group fold")
    oof = {c: np.full(len(y), np.nan) for c in CS}
    for tr, va in folds:
        for c in CS:
            oof[c][va] = estimator(c).fit(X[tr], y[tr]).predict_proba(X[va])[:, 1]
    ap = {c: float(average_precision_score(y, oof[c])) for c in CS}
    C = max(CS, key=lambda c: (ap[c], -c))
    tau = threshold(y, oof[C])
    model = estimator(C).fit(X, y)
    scaler, lr = model.named_steps["standardscaler"], model.named_steps["logisticregression"]
    arrays = {"mean": scaler.mean_, "scale": scaler.scale_, "coef": lr.coef_[0], "intercept": lr.intercept_,
              "C": np.array(C), "threshold": np.array(tau), "feature_names": names}
    meta = {"n_validation": int(len(y)), "positives": int(y.sum()), "groups": int(len(set(g))),
            "C_grid": list(CS), "OOF_AP_by_C": {str(c): v for c, v in ap.items()}, "selected_C": C,
            "threshold_MCC_from_OOF": tau, "cv_seed": int(seed), "sources": src}
    return arrays, meta


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--matrix-dir", type=Path, required=True, help="step 4 output (*_validation_pqve_34.npz)")
    ap.add_argument("--labels", type=Path, required=True,
                    help="frozen inputs.parquet (validation labels and groups; test rows are never read)")
    ap.add_argument("--output", type=Path, required=True, help="weights .npz to write (must not exist)")
    ap.add_argument("--cv-seed", type=int, default=CV_SEED)
    args = ap.parse_args()
    out = args.output.resolve()
    if out.exists():
        raise FileExistsError(f"refusing to overwrite {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    arrays, metas = {}, {}
    for ds in DATASETS:
        a, m = train_dataset(ds, args.matrix_dir.resolve(), args.labels.resolve(), args.cv_seed)
        arrays.update({f"{ds}_{k}": v for k, v in a.items()})
        metas[ds] = m
        print(f"{ds}: C={m['selected_C']} threshold={m['threshold_MCC_from_OOF']:.2f} "
              f"OOF_AP={m['OOF_AP_by_C']}", flush=True)
    metadata = {"schema": "pqve_model_weights_v1", "model": "PQVE (P_pre)", "width": 34,
                "trained_on": "validation split only", "datasets": metas}
    np.savez_compressed(out, metadata_json=np.array(json.dumps(metadata, ensure_ascii=False)), **arrays)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
