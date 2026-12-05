"""Shared code of the step 8 scripts: one script per RQ2/RQ3 variant of LAVE (P_post), label-free scoring.

Each variant is refit on the validation cohort with exactly the step 6 recipe (grouped 3-fold OOF AP picks C
from the same grid, ties to the smaller C, then a final MM fit on all validation rows) after one change to
the validation and test feature matrices; that change is the only thing a variant script defines.

The full model is refit too and must reproduce the step 7 P_post predictions, which proves that the same
matrices, penalty and CV seed are in use. The variant's test predictions are written without test labels and
hashed in score_lock.json (linked to the step 7 predictions hash). Evaluation (metrics, deltas, bootstrap CI)
is done on these frozen predictions by the scripts in evaluating/ablation_rq2_rq4/.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step6_train_lave as s6  # noqa: E402

SIGNAL_EPS = 1e-6
NOCPG_DEFAULT = s6.REPO / "GRACE" / "B2s" / "B2-nocpg"


def logit(p):
    q = np.clip(np.asarray(p, np.float64), SIGNAL_EPS, 1.0 - SIGNAL_EPS)
    return np.log(q) - np.log1p(-q)


def load_test(matrix_dir: Path, ds: str):
    path = matrix_dir / f"{ds}_test_lave_raw47.npz"
    with np.load(path, allow_pickle=False) as z:
        ids, X, names = z["ids"].astype(str), np.asarray(z["X"], np.float64), z["feature_names"].astype(str)
    order = np.argsort(ids, kind="stable")
    return ids[order], X[order], names, path


def load_nocpg(root: Path, ds: str, split: str, ids: np.ndarray):
    sub = "validation_outputs" if split == "validation" else "kaggle_test_output"
    path = root / sub / ds / f"b2_nocpg_{ds}_{split}" / ds / split / "records.jsonl"
    vals = {}
    with path.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            if (r.get("dataset") != ds or r.get("split") != split or r.get("arm") not in ("B2_nocpg", "B2-nocpg")
                    or int(r.get("seed", -1)) != 42 or not r.get("valid")):
                raise ValueError(f"B2_nocpg provenance mismatch in {path}")
            rid, v = str(r["id"]), float(r["s"])
            if rid in vals or not np.isfinite(v) or not 0.0 <= v <= 1.0:
                raise ValueError(f"duplicate/invalid B2_nocpg score {rid} in {path}")
            vals[rid] = v
    if set(vals) != set(ids):
        raise ValueError(f"B2_nocpg {ds}/{split}: ID coverage mismatch ({len(vals)} vs {len(ids)})")
    return np.array([vals[i] for i in ids]), {"path": s6.rel(path), "sha256": s6.sha256(path)}


def check_signals(X: np.ndarray, names: list[str], where: str) -> None:
    """The stored logit signals must equal the ones recomputed from the stored family scores."""
    col = {n: i for i, n in enumerate(names)}
    b2 = logit(X[:, col["B2"]])
    expect = np.column_stack([b2, b2 - logit(X[:, col["B2-flip"]]), b2 - logit(X[:, col["B2-nolabel"]])])
    got = X[:, [col["B2_logodds"], col["B2_minus_flip_logodds"], col["B2_minus_nolabel_logodds"]]]
    if not np.allclose(got, expect, rtol=0, atol=1e-9):
        raise ValueError(f"{where}: stored B2 signals differ from the family scores")


def replace_b2(X: np.ndarray, names: list[str], b2_new: np.ndarray) -> np.ndarray:
    col = {n: i for i, n in enumerate(names)}
    X = X.copy()
    X[:, col["B2"]] = b2_new
    b2 = logit(b2_new)
    X[:, col["B2_logodds"]] = b2
    X[:, col["B2_minus_flip_logodds"]] = b2 - logit(X[:, col["B2-flip"]])
    X[:, col["B2_minus_nolabel_logodds"]] = b2 - logit(X[:, col["B2-nolabel"]])
    return X


def fit_and_score(Xv, yv, gv, Xt, penalty, seed):
    C, ap, tau = s6.select_c(Xv, yv, gv, penalty, seed)
    prep = s6.prepare(Xv, penalty)
    theta, diag = s6.fit(s6.design(Xv, prep), yv, C, prep["penalty"])
    if not diag["converged"]:
        raise RuntimeError(f"final MM fit did not converge ({diag})")
    eta = np.column_stack([np.ones(len(Xt)), s6.design(Xt, prep)]) @ theta
    return 1.0 / (1.0 + np.exp(-eta)), {"selected_C": C, "OOF_AP_by_C": {str(c): v for c, v in ap.items()},
                                        "threshold_MCC_from_OOF": tau, "iterations": diag["iterations"]}


def run(variant: str, description: str, transform: Callable, needs_nocpg: bool = False) -> int:
    """transform(Xv, Xt, names, ids_v, ids_t, nocpg_root, ds) -> (Xv', Xt', details) changes the feature matrices."""
    ap = argparse.ArgumentParser(description=description)
    ap.add_argument("--matrix-dir", type=Path, required=True, help="step 4 output")
    ap.add_argument("--labels", type=Path, required=True, help="frozen inputs.parquet (validation labels only are used)")
    ap.add_argument("--step7-dir", type=Path, required=True, help="step 7 output (frozen P_post to reproduce)")
    if needs_nocpg:
        ap.add_argument("--nocpg-root", type=Path, default=NOCPG_DEFAULT, help="B2_nocpg validation/test records")
    ap.add_argument("--interaction-penalty", type=float, default=1.0, help="must match the step 6 run")
    ap.add_argument("--cv-seed", type=int, default=s6.CV_SEED)
    ap.add_argument("--output-dir", type=Path, required=True, help="must be new or empty")
    args = ap.parse_args()
    for name in ("matrix_dir", "labels", "step7_dir", "nocpg_root", "output_dir"):
        if getattr(args, name, None) is not None:
            setattr(args, name, getattr(args, name).resolve())
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if any(args.output_dir.iterdir()):
        raise FileExistsError(f"output directory must be empty: {args.output_dir}")

    base_lock = json.loads((args.step7_dir / "score_lock.json").read_text(encoding="utf-8"))
    base_path = args.step7_dir / "frozen_test_predictions.csv"
    if s6.sha256(base_path) != base_lock["predictions_sha256"]:
        raise RuntimeError("step 7 prediction hash mismatch")
    base = pd.read_csv(base_path, dtype={"id": str})
    frames, locks = [], {}
    for ds in s6.DATASETS:
        ids_v, Xv, names, yv, gv, src = s6.load_validation(args.matrix_dir, args.labels, ds)
        ids_t, Xt, names_t, tpath = load_test(args.matrix_dir, ds)
        names = list(names)
        if names != list(names_t):
            raise ValueError(f"{ds}: validation/test column names differ")
        check_signals(Xv, names, f"{ds}/validation")
        check_signals(Xt, names, f"{ds}/test")
        expected = base[base.dataset == ds].set_index("id").loc[ids_t]["P_post"].to_numpy(float)
        info = {"test_matrix_sha256": s6.sha256(tpath), "validation_sources": src,
                "interaction_penalty": args.interaction_penalty}

        full, meta = fit_and_score(Xv, yv, gv, Xt, args.interaction_penalty, args.cv_seed)
        if not np.allclose(full, expected, rtol=0, atol=1e-9):
            raise AssertionError(f"{ds}: refit full model does not reproduce the step 7 P_post predictions "
                                 "(same matrices, penalty and seed are required)")
        info["full_model_check"] = {"reproduces_step7_P_post": True, **meta}

        A, B, details = transform(Xv, Xt, names, ids_v, ids_t, getattr(args, "nocpg_root", None), ds)
        scores, meta = fit_and_score(A, yv, gv, B, args.interaction_penalty, args.cv_seed)
        info["variant"] = {**details, **meta}
        print(f"{ds}: {variant} C={meta['selected_C']}", flush=True)
        frames.append(pd.DataFrame({"dataset": ds, "id": ids_t, variant: scores}))
        locks[ds] = info
    pred = pd.concat(frames, ignore_index=True)
    pred_path = args.output_dir / "frozen_predictions.csv"
    pred.to_csv(pred_path, index=False, float_format="%.17g")
    lock = {"phase": "scored_without_test_labels", "variant": variant, "predictions_sha256": s6.sha256(pred_path),
            "step7_predictions_sha256": base_lock["predictions_sha256"], "datasets": locks}
    (args.output_dir / "score_lock.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {pred_path} and score_lock.json (no test labels were read)")
    return 0
