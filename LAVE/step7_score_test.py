"""Step 7: score the test split with the trained LAVE (P_post) and take the B2 / B0 scores, without test labels.

LAVE scores come from the step 6 weights file and the test matrices; B2 and B0 scores come from the
benchmark JSON. The predictions are written to a CSV and hashed in score_lock.json. No label or group is
read here. P_pre (PQVE) is trained and scored by PQVE/, and AP / AUROC / MCC, the paired bootstrap deltas
and the comparison with the report are computed from the frozen predictions by evaluating/.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step6_train_lave as s6  # noqa: E402  (shared loader/constants)

DATASETS = ("devign", "reveal")


def sha256(path: Path) -> str:
    return s6.sha256(path)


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
        path = args.matrix_dir / f"{ds}_test_lave_raw47.npz"
        with np.load(path, allow_pickle=False) as z:
            ids, X = z["ids"].astype(str), np.asarray(z["X"], np.float64)
        order = np.argsort(ids, kind="stable")
        ids, X = ids[order], X[order]
        frames.append(pd.DataFrame({
            "dataset": ds, "id": ids, "P_post": lave_scores(weights, ds, X),
            "B2": benchmark_scores(bench, "B2", ds, ids), "B0": benchmark_scores(bench, "B0", ds, ids)}))
        locks[ds] = {"P_post_C": float(weights[f"{ds}_C"]), "test_matrix_sha256": sha256(path)}
        print(f"{ds}: P_post C={locks[ds]['P_post_C']}", flush=True)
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
    ap.add_argument("--output-dir", type=Path, required=True, help="must be new or empty")
    args = ap.parse_args()
    for name in ("weights", "matrix_dir", "benchmark_results", "output_dir"):
        setattr(args, name, getattr(args, name).resolve())
    args.output_dir.mkdir(parents=True, exist_ok=True)
    if any(args.output_dir.iterdir()):
        raise FileExistsError(f"output directory must be empty: {args.output_dir}")
    pred_path, _ = score_phase(args, args.output_dir)
    print(f"Wrote {pred_path} and score_lock.json (no test labels were read)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
