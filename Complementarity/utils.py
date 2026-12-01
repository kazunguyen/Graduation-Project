"""Shared helpers for the Complementarity scripts.

Statistics and the label table come from evaluating/common.py (paired group bootstrap, 5,000 draws, seed 20261117,
groups = commit / file); the meta-model recipe (StandardScaler + L2 logistic regression, C grid, grouped 3-fold OOF,
MCC threshold rule) is PQVE's (PQVE/step6_train_pqve.py), so PQVE and PQVE-B2 use exactly the same folds,
scaler, C grid and threshold rule.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score
from sklearn.model_selection import StratifiedGroupKFold

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "evaluating"))
sys.path.insert(0, str(REPO / "PQVE"))
import common as ev  # noqa: E402  evaluating/common.py
import step6_train_pqve as pq  # noqa: E402  PQVE recipe

DATASETS = ev.DATASETS
LABELS = ev.LABELS
sha256 = ev.sha256
FREEZE = REPO / "GRACE/output/research_freeze_20261101"
REGISTRY = REPO / "GRACE/benchmarking/thresholds.json"
BENCHMARK = REPO / "GRACE/benchmarking/output/benchmark_results.json"
X34_DIR = REPO / "PQVE/output/matrices"
ANCHOR_NPZ = REPO / "LAVE/input/sup_inputs/cache/anchor_npz"
P_GATE_COLUMN = 5          # position of p_gate among the 34 SRC-34 columns
BUDGETS = (0.05, 0.10, 0.25)
N_RANDOM = 20
RANDOM_SEED = 42


def rel(path) -> str:
    try:
        return Path(path).resolve().relative_to(REPO).as_posix()
    except ValueError:
        return Path(path).resolve().as_posix()


class Timer:
    """CPU seconds (all threads of this process) and wall seconds of a block."""

    def __enter__(self):
        self._c, self._w = time.process_time(), time.perf_counter()
        return self

    def __exit__(self, *exc):
        self.cpu, self.wall = time.process_time() - self._c, time.perf_counter() - self._w


# ------------------------------------------------------------------ data
def labels(ds: str, split: str):
    """IDs (sorted), labels and group IDs of one frozen split. Test labels are only read by step3_evaluate.py."""
    t = pd.read_parquet(LABELS, columns=["id", "dataset", "split", "target_label", "group_id"],
                        filters=[("split", "==", split), ("dataset", "==", ds)])
    t["id"] = t["id"].astype(str)
    t = t.sort_values("id", kind="stable").reset_index(drop=True)
    return t["id"].to_numpy(str), t["target_label"].to_numpy(int), t["group_id"].astype(str).to_numpy()


def x34(ds: str, split: str):
    """The 34 SRC-34 columns (PQVE step 4 output), rows sorted by ID."""
    with np.load(X34_DIR / f"{ds}_{split}_pqve_34.npz", allow_pickle=False) as z:
        ids, X, names = z["ids"].astype(str), np.asarray(z["X"], np.float64), z["feature_names"].astype(str)
    order = np.argsort(ids, kind="stable")
    if names[P_GATE_COLUMN] != "p_gate":
        raise ValueError(f"{ds}/{split}: column {P_GATE_COLUMN} is {names[P_GATE_COLUMN]}, expected p_gate")
    return ids[order], X[order]


_B2: dict = {}


def b2_scores(ds: str, split: str, ids: np.ndarray) -> np.ndarray:
    """B2 score s (seed 42) for the given IDs, from the benchmark output; NaN when an ID has no score."""
    if not _B2:
        for e in json.loads(BENCHMARK.read_text(encoding="utf-8"))["arms"]["B2"]:
            if int(e["seed"]) == 42:
                _B2[e["dataset"], e["split"]] = {p["id"]: float(p["score"]) for p in e["predictions"]}
    table = _B2[ds, split]
    return np.array([table.get(i, np.nan) for i in ids], float)


def b2_tau(ds: str) -> float:
    return float(json.loads(REGISTRY.read_text(encoding="utf-8"))["thresholds"][f"{ds}|B2|42"]["tau"])


# ------------------------------------------------------------------ meta-model (PQVE recipe)
def expert_features(s, valid, p_gate):
    """The four columns made from the B2 score: value, valid flag, value x p_gate, value - p_gate (invalid expert: 0.5, flag 0)."""
    v = np.where(valid, s, 0.5)
    return np.column_stack([v, valid.astype(float), v * p_gate, v - p_gate])


def fit_meta(X, y, g, seed=pq.CV_SEED):
    """PQVE recipe: grouped 3-fold OOF over pq.CS, C by pooled OOF AP (ties to the smaller C), MCC threshold on the
    OOF probabilities, final fit on all rows. Returns (model, C, tau, oof, AP by C)."""
    folds = list(StratifiedGroupKFold(3, shuffle=True, random_state=int(seed)).split(np.zeros(len(y)), y, g))
    oof = {c: np.full(len(y), np.nan) for c in pq.CS}
    for tr, va in folds:
        for c in pq.CS:
            oof[c][va] = pq.estimator(c).fit(X[tr], y[tr]).predict_proba(X[va])[:, 1]
    ap = {c: float(average_precision_score(y, oof[c])) for c in pq.CS}
    C = max(pq.CS, key=lambda c: (ap[c], -c))
    tau = pq.threshold(y, oof[C])
    return pq.estimator(C).fit(X, y), C, tau, oof[C], ap


# ------------------------------------------------------------------ thresholded metrics from counts
def counts(y, f):
    y, f = np.asarray(y, int), np.asarray(f, int)
    return (int(((f == 1) & (y == 1)).sum()), int(((f == 1) & (y == 0)).sum()),
            int(((f == 0) & (y == 1)).sum()), int(((f == 0) & (y == 0)).sum()))


def from_counts(tp, fp, fn, tn):
    """MCC, balanced accuracy and F1 from confusion counts; works on scalars and arrays (NaN when undefined)."""
    tp, fp, fn, tn = (np.asarray(v, float) for v in (tp, fp, fn, tn))
    with np.errstate(divide="ignore", invalid="ignore"):
        den = np.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
        mcc = np.where(den > 0, (tp * tn - fp * fn) / den, np.nan)
        ba = 0.5 * (tp / (tp + fn) + tn / (tn + fp))
        f1 = 2 * tp / (2 * tp + fp + fn)
    return {"mcc": mcc, "ba": ba, "f1": f1}


def metrics_of(y, f):
    m = from_counts(*counts(y, f))
    return {k: float(v) for k, v in m.items()}


def boot_counts(W, y, F):
    """Weighted confusion counts for every bootstrap draw (rows of W) and every predictor (columns of F)."""
    yv = np.asarray(y, float)
    tp, fp = W @ (F * yv[:, None]), W @ (F * (1 - yv)[:, None])
    pos, neg = W @ yv, W @ (1 - yv)
    return tp, fp, pos[:, None] - tp, neg[:, None] - fp


def ci(x):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    return [float(np.percentile(x, 2.5)), float(np.percentile(x, 97.5))]
