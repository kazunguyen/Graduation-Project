"""Supervised anchors SUP-LR, SUP-MLP and SUP-METRIC (3 seeds), label-free test scoring.

Training set: the frozen donor bank (train rows with keep_in_bank=true; Devign 21,691, ReVeal 17,636). The threshold
of every arm/seed is the MCC maximiser on the validation split (0.01..0.99, ties: closest to 0.5, then smaller).
  SUP-LR      StandardScaler + L2 logistic regression (C = 1) on the 768-d frozen CodeT5 embedding
  SUP-MLP     StandardScaler + MLP (128 hidden units, early stopping) on the same embedding
  SUP-METRIC  StandardScaler + L2 logistic regression (C = 1) on the 26 static code metrics (LAVE step 2)
CodeT5 is never run: the cached vectors prepared by LAVE step 1 are used. No test label is read. Also records CPU and
wall seconds of every fit and of predicting 1,000 rows.

Run (WSL, from the repository root):

    python Complementarity/step1_train_anchors.py --output-dir Complementarity/output/anchors
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import matthews_corrcoef, roc_auc_score
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
import utils as U  # noqa: E402

ARMS = ("SUP-LR", "SUP-MLP", "SUP-METRIC")
SEEDS = (42, 43, 44)
VENDOR = U.REPO / "LAVE/vendor/h3b"


def make_model(arm: str, seed: int):
    if arm in ("SUP-LR", "SUP-METRIC"):
        return make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000, random_state=seed))
    return make_pipeline(StandardScaler(), MLPClassifier(hidden_layer_sizes=(128,), alpha=1e-3, batch_size=128,
                                                         learning_rate_init=1e-3, max_iter=200, early_stopping=True,
                                                         validation_fraction=0.1, n_iter_no_change=10,
                                                         random_state=seed))


def read_raw(ds: str, split: str) -> dict:
    out = {}
    with (U.FREEZE / ds / f"{split}_raw.jsonl").open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                out[str(r["id"])] = r["func"]
    return out


def embeddings(ds: str, split: str, ids: np.ndarray) -> np.ndarray:
    with np.load(U.ANCHOR_NPZ / ds / f"{split}.npz", allow_pickle=False) as z:
        pos = {i: k for k, i in enumerate(z["ids"].astype(str))}
        return np.asarray(z["X"], np.float32)[[pos[i] for i in ids]]


def donor_rows(ds: str):
    """Donor-bank rows in the frozen train file order, as LAVE step 1 fits the SUP columns (the row order changes where L-BFGS stops)."""
    ids, y = [], []
    with (U.FREEZE / ds / "train_manifest.jsonl").open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["keep_in_bank"]:
                ids.append(str(r["id"])); y.append(int(r["label"]))
    return np.array(ids), np.array(y)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--output-dir", type=Path, required=True, help="must be new or empty")
    args = ap.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise FileExistsError(f"output directory must be empty: {out}")
    sys.path.insert(0, str(VENDOR))
    from grace_h3v2 import features

    def numeric(funcs):
        return np.asarray(features.numeric([{"code": c} for c in funcs]), np.float64)

    rows, summary, inputs = [], {}, {}
    for ds in U.DATASETS:
        ids_tr, y_tr = donor_rows(ds)
        ids_v, y_v, _ = U.labels(ds, "validation")
        ids_t = U.x34(ds, "test")[0]                       # test IDs only; no test label is read
        raw = {s: read_raw(ds, s) for s in ("train", "validation", "test")}
        E = {"train": embeddings(ds, "train", ids_tr), "validation": embeddings(ds, "validation", ids_v),
             "test": embeddings(ds, "test", ids_t)}
        N = {"train": numeric([raw["train"][i] for i in ids_tr]), "validation": numeric([raw["validation"][i] for i in ids_v]),
             "test": numeric([raw["test"][i] for i in ids_t])}
        print(f"{ds}: train donors {len(ids_tr)} (positives {int(y_tr.sum())}), validation {len(ids_v)}, test {len(ids_t)}", flush=True)
        h3b = U.x34(ds, "test")[1][:, 0]                   # SUP-LR logit column of SRC-34 (column 1), label-free
        with U.Timer() as metrics_time:                    # cost of the 26 static metrics for 1,000 test functions
            numeric([raw["test"][i] for i in ids_t[:1000]])
        summary[ds] = {"n_train_donors": int(len(ids_tr)), "train_positives": int(y_tr.sum()),
                       "static_metrics_1000_cpu_seconds": metrics_time.cpu,
                       "static_metrics_1000_wall_seconds": metrics_time.wall, "arms": {}}
        for arm in ARMS:
            Xtr, Xv, Xt = ((E if arm != "SUP-METRIC" else N)[s] for s in ("train", "validation", "test"))
            for seed in SEEDS:
                model = make_model(arm, seed)
                with U.Timer() as fit:
                    model.fit(Xtr, y_tr)
                with U.Timer() as pred:
                    for _ in range(5):
                        model.predict_proba(Xt[:1000])
                p_v, p_t = model.predict_proba(Xv)[:, 1], model.predict_proba(Xt)[:, 1]
                tau = U.pq.threshold(y_v, p_v)
                est = model.steps[-1][1]
                info = {"tau": tau, "validation_MCC_at_tau": float(matthews_corrcoef(y_v, p_v >= tau)),
                        "validation_AUROC": float(roc_auc_score(y_v, p_v)),
                        "fit_cpu_seconds": fit.cpu, "fit_wall_seconds": fit.wall,
                        "predict_1000_cpu_seconds": pred.cpu / 5, "predict_1000_wall_seconds": pred.wall / 5,
                        "iterations": int(np.max(getattr(est, "n_iter_", 0)))}
                if arm == "SUP-LR":                         # must equal column 1 of SRC-34 (the SUP-LR column of LAVE step 1)
                    q = np.clip(p_t, 1e-6, 1 - 1e-6)
                    info["max_abs_test_logit_diff_vs_SRC34_column_1"] = float(np.max(np.abs(np.log(q / (1 - q)) - h3b)))
                summary[ds]["arms"][f"{arm}|{seed}"] = info
                for split, ids, p in (("validation", ids_v, p_v), ("test", ids_t, p_t)):
                    rows.append(pd.DataFrame({"dataset": ds, "split": split, "id": ids, "arm": arm, "seed": seed, "score": p}))
                print(f"  {arm} seed {seed}: tau={tau:.2f} val MCC={info['validation_MCC_at_tau']:.4f} "
                      f"AUROC={info['validation_AUROC']:.4f} fit {fit.cpu:.1f} CPU-s", flush=True)
        inputs[ds] = {"train_manifest_sha256": U.sha256(U.FREEZE / ds / "train_manifest.jsonl"),
                      "codet5_train_npz_sha256": U.sha256(U.ANCHOR_NPZ / ds / "train.npz"),
                      "codet5_validation_npz_sha256": U.sha256(U.ANCHOR_NPZ / ds / "validation.npz"),
                      "codet5_test_npz_sha256": U.sha256(U.ANCHOR_NPZ / ds / "test.npz")}
    scores = out / "anchor_scores.csv"
    pd.concat(rows, ignore_index=True).to_csv(scores, index=False, float_format="%.17g")
    (out / "anchor_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    lock = {"phase": "scored_without_test_labels", "predictions_sha256": U.sha256(scores),
            "summary_sha256": U.sha256(out / "anchor_summary.json"), "arms": list(ARMS), "seeds": list(SEEDS),
            "training_set": "frozen donor bank (train rows with keep_in_bank=true)", "inputs": inputs}
    (out / "score_lock.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {scores}, anchor_summary.json and score_lock.json (no test labels were read)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
