"""Train/fit the LAVE (P_post) logistic model on the validation split and export its weights.

Follows Section 5.3-5.4 of the Ext20 report:
  * raw input = 47 columns (34 SRC-34 + 10 LLM scores + 3 prompt signals) from step 4;
  * per fold/fit: StandardScaler on the three blocks, 102 products (34 x 3) of the scaled
    SRC-34 and signal columns, each product re-centred/scaled -> 149-column design;
  * logit = b + w.x, loss = sum logistic + (sum penalty_j w_j^2) / (2C), intercept unpenalised
    (penalty_j = 1 for the 47 main effects, --interaction-penalty for the 102 products),
    solved by majorization-minimization (quarter-Hessian majorizer);
  * C chosen from {0.001, 0.01, 0.05, 0.1, 1.0} by pooled grouped 3-fold OOF AP (ties -> smaller C),
    then everything is refit on the whole validation split;
  * the model's own MCC threshold is the maximiser on the OOF probabilities of the chosen C (the same rule as PQVE).

Only validation rows are used. No test labels, scores or matrices are read.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from scipy.linalg import cho_factor, cho_solve
from scipy.special import expit
from sklearn.metrics import average_precision_score, matthews_corrcoef
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.preprocessing import StandardScaler

BASE_W, FAMILY_W, SIGNAL_W = 34, 10, 3
RAW_W = BASE_W + FAMILY_W + SIGNAL_W            # 47
INTER_W = BASE_W * SIGNAL_W                      # 102
DESIGN_W = RAW_W + INTER_W                       # 149
CS = (0.001, 0.01, 0.05, 0.1, 1.0)
DATASETS = ("devign", "reveal")
CV_SEED = 20364123                               # 20261123 + 100000 + 1000 * 3, as in the report runs
MM_MAX, GRAD_L2_TOL, GRAD_INF_TOL = 100000, 1e-8, 1e-6


REPO = Path(__file__).resolve().parents[1]


def rel(path: Path) -> str:
    """Repo-relative POSIX path when possible, so recorded provenance is machine-independent."""
    path = Path(path).resolve()
    try:
        return path.relative_to(REPO).as_posix()
    except ValueError:
        return path.as_posix()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---------------------------------------------------------------- design matrix
def prepare(X: np.ndarray, interaction_penalty: float) -> dict:
    """Fit scalers and interaction statistics on the given (training) rows only."""
    X = np.asarray(X, dtype=np.float64)
    if X.ndim != 2 or X.shape[1] != RAW_W or not np.isfinite(X).all():
        raise ValueError("invalid raw LAVE matrix (expected finite n x 47)")
    s_h = StandardScaler().fit(X[:, :BASE_W])
    s_f = StandardScaler().fit(X[:, BASE_W:BASE_W + FAMILY_W])
    s_s = StandardScaler().fit(X[:, BASE_W + FAMILY_W:])
    prep = {"h": s_h, "f": s_f, "s": s_s}
    xh, xf, xs = _scale(X, prep)
    raw = np.einsum("ni,nj->nij", xh, xs).reshape(len(X), INTER_W)
    prep["inter_mean"] = raw.mean(axis=0)
    scale = raw.std(axis=0)
    prep["inter_scale"] = np.where(scale > 1e-12, scale, 1.0)
    prep["penalty"] = np.r_[np.ones(RAW_W), np.full(INTER_W, float(interaction_penalty))]
    return prep


def _scale(X, prep):
    return (prep["h"].transform(X[:, :BASE_W]),
            prep["f"].transform(X[:, BASE_W:BASE_W + FAMILY_W]),
            prep["s"].transform(X[:, BASE_W + FAMILY_W:]))


def design(X: np.ndarray, prep: dict) -> np.ndarray:
    X = np.asarray(X, dtype=np.float64)
    xh, xf, xs = _scale(X, prep)
    raw = np.einsum("ni,nj->nij", xh, xs).reshape(len(X), INTER_W)
    z = np.column_stack([xh, xf, xs, (raw - prep["inter_mean"]) / prep["inter_scale"]])
    if z.shape[1] != DESIGN_W or not np.isfinite(z).all():
        raise FloatingPointError("design matrix is not finite / not 149 columns")
    return z


# ---------------------------------------------------------------- MM solver
def _value_grad(theta, U, y, C, pen):
    eta = U @ theta
    slopes = theta[1:]
    value = float(np.sum(np.logaddexp(0.0, eta) - y * eta) + 0.5 * np.sum(pen * slopes ** 2) / C)
    grad = U.T @ (expit(eta) - y)
    grad[1:] += pen * slopes / C
    return value, grad


def fit(Z: np.ndarray, y: np.ndarray, C: float, pen: np.ndarray) -> tuple[np.ndarray, dict]:
    """Minimise logistic loss + penalty with the quarter-Hessian MM iteration."""
    y = np.asarray(y, dtype=np.float64)
    U = np.column_stack([np.ones(len(Z)), Z])
    M = 0.25 * (U.T @ U)
    M[1:, 1:] += np.diag(pen) / C
    fac = cho_factor(M, lower=True)
    theta = np.zeros(U.shape[1])
    f0, g = _value_grad(theta, U, y, C, pen)
    it = 0
    while it < MM_MAX and np.linalg.norm(g) > GRAD_L2_TOL:
        theta = theta + cho_solve(fac, -g)
        _, g = _value_grad(theta, U, y, C, pen)
        it += 1
    f1, g = _value_grad(theta, U, y, C, pen)
    g2, gi = float(np.linalg.norm(g)), float(np.linalg.norm(g, np.inf))
    ok = bool(np.isfinite(theta).all() and g2 <= GRAD_L2_TOL and gi <= GRAD_INF_TOL and f1 <= f0)
    return theta, {"C": float(C), "iterations": it, "converged": ok, "final_objective": f1,
                   "initial_objective": f0, "gradient_l2": g2, "gradient_inf": gi}


# ---------------------------------------------------------------- data
def load_validation(matrix_dir: Path, labels_path: Path, dataset: str):
    """Raw47 rows aligned (sorted by ID) with frozen validation labels and group IDs."""
    import pandas as pd
    path = matrix_dir / f"{dataset}_validation_lave_raw47.npz"
    with np.load(path, allow_pickle=False) as z:
        ids, X, names = z["ids"].astype(str), np.asarray(z["X"], np.float64), z["feature_names"].astype(str)
    if X.shape != (len(ids), RAW_W) or len(set(ids)) != len(ids):
        raise ValueError(f"unexpected raw matrix in {path}")
    table = pd.read_parquet(labels_path, columns=["id", "dataset", "split", "target_label", "group_id"],
                            filters=[("split", "==", "validation"), ("dataset", "==", dataset)])
    table["id"] = table["id"].astype(str)
    if table["id"].duplicated().any() or table["group_id"].isna().any() or set(table["id"]) != set(ids):
        raise ValueError(f"{dataset}: matrix IDs do not match the frozen validation label table")
    table = table.set_index("id")
    order = np.argsort(ids, kind="stable")            # same row order as the report runs
    ids, X = ids[order], X[order]
    y = table.loc[ids, "target_label"].to_numpy(np.int8)
    groups = table.loc[ids, "group_id"].astype(str).to_numpy()
    return ids, X, names, y, groups, {"matrix": rel(path), "matrix_sha256": sha256(path),
                                       "labels_table": rel(labels_path), "labels_sha256": sha256(labels_path)}


# ---------------------------------------------------------------- C selection + final fit
def threshold(y, p):
    """MCC-maximising threshold on 0.01..0.99 (ties: closest to 0.5, then the smaller), as in PQVE step 6."""
    ts = np.arange(0.01, 1, 0.01)
    return float(max(ts, key=lambda t: (matthews_corrcoef(y, p >= t), -abs(t - 0.5), -t)))


def select_c(X, y, groups, interaction_penalty, seed):
    folds = list(StratifiedGroupKFold(3, shuffle=True, random_state=int(seed)).split(np.zeros(len(y)), y, groups))
    for tr, va in folds:
        if len(np.unique(y[tr])) < 2 or len(np.unique(y[va])) < 2 or set(groups[tr]) & set(groups[va]):
            raise ValueError("invalid group fold")
    oof = {c: np.full(len(y), np.nan) for c in CS}
    for k, (tr, va) in enumerate(folds):
        prep = prepare(X[tr], interaction_penalty)
        Ztr, Zva = design(X[tr], prep), design(X[va], prep)
        for c in CS:
            theta, diag = fit(Ztr, y[tr], c, prep["penalty"])
            if not diag["converged"]:
                raise RuntimeError(f"fold {k} C={c}: MM fit did not converge ({diag})")
            oof[c][va] = np.column_stack([np.ones(len(Zva)), Zva]) @ theta
    ap = {c: float(average_precision_score(y, oof[c])) for c in CS}
    chosen = max(CS, key=lambda c: (ap[c], -c))
    return chosen, ap, threshold(y, 1.0 / (1.0 + np.exp(-oof[chosen])))


def train_dataset(dataset, matrix_dir, labels_path, interaction_penalty, seed):
    ids, X, names, y, groups, src = load_validation(matrix_dir, labels_path, dataset)
    C, ap, tau = select_c(X, y, groups, interaction_penalty, seed)
    prep = prepare(X, interaction_penalty)
    theta, diag = fit(design(X, prep), y, C, prep["penalty"])
    if not diag["converged"]:
        raise RuntimeError(f"{dataset}: final MM fit did not converge ({diag})")
    feature_names = list(names) + [f"{b}__x__{s}" for b in names[:BASE_W] for s in names[BASE_W + FAMILY_W:]]
    arrays = {
        "intercept": theta[:1], "coef": theta[1:], "theta": theta, "feature_names": np.array(feature_names),
        "h3_mean": prep["h"].mean_, "h3_scale": prep["h"].scale_,
        "family_mean": prep["f"].mean_, "family_scale": prep["f"].scale_,
        "signal_mean": prep["s"].mean_, "signal_scale": prep["s"].scale_,
        "interaction_mean": prep["inter_mean"], "interaction_scale": prep["inter_scale"],
        "penalty_diagonal": prep["penalty"], "C": np.array(C), "threshold": np.array(tau),
    }
    meta = {"n_validation": int(len(y)), "positives": int(y.sum()), "groups": int(len(set(groups))),
            "C_grid": list(CS), "OOF_AP_by_C": {str(c): v for c, v in ap.items()}, "selected_C": C,
            "threshold_MCC_from_OOF": tau, "cv_seed": int(seed), "interaction_penalty": float(interaction_penalty),
            "final_solver": diag, "sources": src}
    return arrays, meta


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--matrix-dir", type=Path, required=True,
                    help="step 4 output (needs *_validation_lave_raw47.npz)")
    ap.add_argument("--labels", type=Path, required=True,
                    help="frozen inputs.parquet (validation labels and commit/file group IDs; test rows are never read)")
    ap.add_argument("--output", type=Path, required=True, help="weights .npz to write (must not exist)")
    ap.add_argument("--interaction-penalty", type=float, default=1.0,
                    help="relative L2 penalty on the 102 products. Default 1.0 is the uniform ridge used "
                         "for the reported LAVE results; 10.0 reproduces the superseded pre-30/11 numbers")
    ap.add_argument("--cv-seed", type=int, default=CV_SEED)
    args = ap.parse_args()
    out = args.output.resolve()
    if out.exists():
        raise FileExistsError(f"refusing to overwrite {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    arrays, metas = {}, {}
    for ds in DATASETS:
        a, m = train_dataset(ds, args.matrix_dir.resolve(), args.labels.resolve(),
                             args.interaction_penalty, args.cv_seed)
        arrays.update({f"{ds}_{k}": v for k, v in a.items()})
        metas[ds] = m
        print(f"{ds}: C={m['selected_C']} threshold={m['threshold_MCC_from_OOF']:.2f} OOF_AP={m['OOF_AP_by_C']} "
              f"iterations={m['final_solver']['iterations']}", flush=True)
    metadata = {"schema": "lave_model_weights_v1", "model": "LAVE (P_post)", "design_width": DESIGN_W,
                "theta_layout": "intercept, 34 SRC-34, 10 LLM, 3 signals, 102 products",
                "trained_on": "validation split only", "datasets": metas}
    np.savez_compressed(out, metadata_json=np.array(json.dumps(metadata, ensure_ascii=False)), **arrays)
    manifest = out.with_suffix(".json")
    manifest.write_text(json.dumps({**metadata, "weights_file": out.name, "weights_sha256": sha256(out)},
                                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out} and {manifest}")


if __name__ == "__main__":
    sys.exit(main())
