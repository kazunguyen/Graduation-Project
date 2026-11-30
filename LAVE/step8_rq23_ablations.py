"""Step 8: RQ2/RQ3 ablations of LAVE (P_post) on the locked test split, in two phases.

Each variant is refit on the validation cohort with exactly the Step 6 recipe (grouped 3-fold OOF AP
picks C from the same grid, ties to the smaller C, then a final MM fit on all validation rows):

    RQ2_no_B2_flip_cue      B2-flip score and the B2 - B2-flip signal replaced by their validation mean
    RQ2_no_B2_nolabel_cue   B2-nolabel score and the B2 - B2-nolabel signal replaced by their validation mean
    RQ2_no_B2_rand_mean     the B2-rand seed-mean score replaced by its validation mean
    RQ3_B2_replaced_by_B2_nocpg  the B2 score is replaced by B2_nocpg (prompt without the target CPG), and
                                 the three B2-derived logit signals are recomputed from it

A column set to its validation mean is constant, so after fold-local scaling it and its 34 interaction
products are exactly zero. The full model is refit too and must reproduce the Step 7 P_post predictions.

Phase 1 writes label-free test predictions and their SHA-256. Phase 2 re-checks the hash, then reads test
labels and reports Delta = M(P_post) - M(variant) with a 5,000-draw paired group bootstrap, using the
P_pre MCC threshold locked in Step 7.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step6_train_lave as s6  # noqa: E402
import step7_evaluate_test as s7  # noqa: E402

SIGNAL_EPS = 1e-6
NOCPG_DEFAULT = s6.REPO / "ext20-reproduction" / "GRACE-summary" / "B2_nocpg"
VARIANTS = ("RQ2_no_B2_flip_cue", "RQ2_no_B2_nolabel_cue", "RQ2_no_B2_rand_mean", "RQ3_B2_replaced_by_B2_nocpg")
DROPS = {
    "RQ2_no_B2_flip_cue": ("B2-flip", "B2_minus_flip_logodds"),
    "RQ2_no_B2_nolabel_cue": ("B2-nolabel", "B2_minus_nolabel_logodds"),
    "RQ2_no_B2_rand_mean": ("mean_B2-rand_42_43_44",),
}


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
            if (r.get("dataset") != ds or r.get("split") != split or r.get("arm") != "B2_nocpg"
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
    C, ap = s6.select_c(Xv, yv, gv, penalty, seed)
    prep = s6.prepare(Xv, penalty)
    theta, diag = s6.fit(s6.design(Xv, prep), yv, C, prep["penalty"])
    if not diag["converged"]:
        raise RuntimeError(f"final MM fit did not converge ({diag})")
    eta = np.column_stack([np.ones(len(Xt)), s6.design(Xt, prep)]) @ theta
    return 1.0 / (1.0 + np.exp(-eta)), {"selected_C": C, "OOF_AP_by_C": {str(c): v for c, v in ap.items()},
                                        "iterations": diag["iterations"]}


def score_phase(args, out: Path):
    base_lock = json.loads((args.step7_dir / "score_lock.json").read_text(encoding="utf-8"))
    base_pred_path = args.step7_dir / "frozen_test_predictions.csv"
    if s6.sha256(base_pred_path) != base_lock["predictions_sha256"]:
        raise RuntimeError("Step 7 prediction hash mismatch")
    base = pd.read_csv(base_pred_path, dtype={"id": str})
    frames, locks = [], {}
    for ds in s6.DATASETS:
        ids_v, Xv, names, yv, gv, src = s6.load_validation(args.matrix_dir, args.labels, ds)
        ids_t, Xt, names_t, tpath = load_test(args.matrix_dir, ds)
        names = list(names)
        if names != list(names_t):
            raise ValueError(f"{ds}: validation/test column names differ")
        check_signals(Xv, names, f"{ds}/validation")
        check_signals(Xt, names, f"{ds}/test")
        b = base[base.dataset == ds].set_index("id").loc[ids_t]
        frame = {"dataset": ds, "id": ids_t, "P_post": b["P_post"].to_numpy(float)}
        info = {"P_pre_tau": base_lock["datasets"][ds]["P_pre_tau"], "test_matrix_sha256": s6.sha256(tpath),
                "validation_sources": src, "interaction_penalty": args.interaction_penalty, "variants": {}}

        full, meta = fit_and_score(Xv, yv, gv, Xt, args.interaction_penalty, args.cv_seed)
        if not np.allclose(full, frame["P_post"], rtol=0, atol=1e-9):
            raise AssertionError(f"{ds}: refit full model does not reproduce the Step 7 P_post predictions "
                                 "(same matrices, penalty and seed are required)")
        info["full_model_check"] = {"reproduces_step7_P_post": True, **meta}

        for name in VARIANTS:
            if name in DROPS:
                cols = [names.index(c) for c in DROPS[name]]
                mu = Xv[:, cols].mean(axis=0)
                A, B = Xv.copy(), Xt.copy()
                A[:, cols], B[:, cols] = mu, mu
                extra = {"replaced_by_validation_mean": list(DROPS[name])}
            else:
                nv, nv_src = load_nocpg(args.nocpg_root, ds, "validation", ids_v)
                nt, nt_src = load_nocpg(args.nocpg_root, ds, "test", ids_t)
                A, B = replace_b2(Xv, names, nv), replace_b2(Xt, names, nt)
                extra = {"B2_nocpg_validation": nv_src, "B2_nocpg_test": nt_src}
            frame[name], meta = fit_and_score(A, yv, gv, B, args.interaction_penalty, args.cv_seed)
            info["variants"][name] = {**extra, **meta}
            print(f"{ds}: {name} C={meta['selected_C']}", flush=True)
        frames.append(pd.DataFrame(frame))
        locks[ds] = info
    pred = pd.concat(frames, ignore_index=True)
    pred_path = out / "frozen_ablation_predictions.csv"
    pred.to_csv(pred_path, index=False, float_format="%.17g")
    lock = {"phase": "scored_without_test_labels", "predictions_sha256": s6.sha256(pred_path),
            "step7_predictions_sha256": base_lock["predictions_sha256"], "datasets": locks}
    (out / "score_lock.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    return pred_path, lock


def evaluate_phase(args, pred_path: Path, lock: dict):
    if s6.sha256(pred_path) != lock["predictions_sha256"]:
        raise RuntimeError("prediction hash changed; refusing to read test labels")
    pred = pd.read_csv(pred_path, dtype={"id": str})
    results = {}
    for ds in s6.DATASETS:
        truth = pd.read_parquet(args.labels, columns=["id", "dataset", "split", "target_label", "group_id"],
                                filters=[("split", "==", "test"), ("dataset", "==", ds)])
        truth["id"] = truth["id"].astype(str)
        z = truth.merge(pred[pred.dataset == ds], on=["dataset", "id"], validate="one_to_one").sort_values("id")
        if len(z) != len(truth):
            raise ValueError(f"{ds}: test truth/prediction ID mismatch")
        y, g = z.target_label.to_numpy(np.int8), z.group_id.astype(str).to_numpy()
        tau = lock["datasets"][ds]["P_pre_tau"]
        models = ("P_post",) + VARIANTS
        scores = {m: z[m].to_numpy(float) for m in models}
        point = {m: s7.metrics(y, scores[m], tau) for m in models}
        draws = {v: {k: [] for k in s7.METRICS} for v in VARIANTS}
        valid = 0
        for w in s7.group_draws(g, s7.BOOT_DRAWS, s7.BOOT_SEED):
            ix = np.repeat(np.arange(len(w)), w)
            if len(ix) == 0 or np.unique(y[ix]).size < 2:
                continue
            valid += 1
            full = s7.metrics(y[ix], scores["P_post"][ix], tau)
            for v in VARIANTS:
                m = s7.metrics(y[ix], scores[v][ix], tau)
                for k in s7.METRICS:
                    draws[v][k].append(full[k] - m[k])
        results[ds] = {"n": int(len(y)), "tau": tau, "metrics": point, "valid_bootstrap_draws": valid,
                       "deltas": {f"P_post-{v}": {k: {"delta": point["P_post"][k] - point[v][k],
                                                     "ci95": np.percentile(draws[v][k], [2.5, 97.5]).tolist()}
                                                 for k in s7.METRICS} for v in VARIANTS}}
        print(f"{ds}: evaluated n={len(y)}", flush=True)
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--matrix-dir", type=Path, required=True, help="step 4 output")
    ap.add_argument("--labels", type=Path, required=True, help="frozen inputs.parquet")
    ap.add_argument("--step7-dir", type=Path, required=True, help="step 7 output (frozen P_post/P_pre and tau)")
    ap.add_argument("--nocpg-root", type=Path, default=NOCPG_DEFAULT, help="B2_nocpg validation/test records")
    ap.add_argument("--interaction-penalty", type=float, default=1.0, help="must match the Step 6 run")
    ap.add_argument("--cv-seed", type=int, default=s6.CV_SEED)
    ap.add_argument("--output-dir", type=Path, required=True, help="must be new or empty")
    args = ap.parse_args()
    for name in ("matrix_dir", "labels", "step7_dir", "nocpg_root", "output_dir"):
        setattr(args, name, getattr(args, name).resolve())
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if any(args.output_dir.iterdir()):
        raise FileExistsError(f"output directory must be empty: {args.output_dir}")
    pred_path, lock = score_phase(args, args.output_dir)
    results = evaluate_phase(args, pred_path, lock)
    (args.output_dir / "ablation_metrics.json").write_text(
        json.dumps({"lock": lock, "results": results}, indent=2) + "\n", encoding="utf-8")
    print("\nDelta = M(P_post) - M(variant), 95% CI:")
    for ds, r in results.items():
        for key, d in r["deltas"].items():
            cells = "  ".join(f"{k} {v['delta']:+.4f} [{v['ci95'][0]:+.4f}; {v['ci95'][1]:+.4f}]" for k, v in d.items())
            print(f"  {ds:<7} {key:<40} {cells}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
