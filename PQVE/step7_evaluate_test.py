"""Step 7 (PQVE): score the test split with the trained PQVE and evaluate it.

Phase 1 (label-free): apply the weights from step 6 to the 34 test columns, write the predictions to a CSV
and record its SHA-256. Phase 2: re-check the hash, then read the test labels and compute AP, AUROC and
MCC (threshold = the validation-locked PQVE threshold). The values are compared with the PQVE rows of
Section 6 of the Ext20 report (5 decimals). Exit status 0 only if every value matches.
Test labels are never used before the predictions are frozen.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, matthews_corrcoef, roc_auc_score

DATASETS = ("devign", "reveal")
# PQVE (P_pre) test rows of the report: AP, AUROC, MCC.
REPORT = {"devign": {"AP": 0.68448, "AUROC": 0.71543, "MCC": 0.28681},
          "reveal": {"AP": 0.33865, "AUROC": 0.81252, "MCC": 0.35340}}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def score_phase(weights, matrix_dir: Path, out: Path):
    frames = []
    for ds in DATASETS:
        with np.load(matrix_dir / f"{ds}_test_pqve_34.npz", allow_pickle=False) as z:
            ids, X = z["ids"].astype(str), np.asarray(z["X"], np.float64)
        order = np.argsort(ids, kind="stable")
        ids, X = ids[order], X[order]
        eta = ((X - weights[f"{ds}_mean"]) / weights[f"{ds}_scale"]) @ weights[f"{ds}_coef"] + weights[f"{ds}_intercept"][0]
        frames.append(pd.DataFrame({"dataset": ds, "id": ids, "P_pre": 1.0 / (1.0 + np.exp(-eta))}))
    pred = pd.concat(frames, ignore_index=True)
    path = out / "frozen_test_predictions.csv"
    pred.to_csv(path, index=False, float_format="%.17g")
    return path, sha(path)


def evaluate_phase(pred_path: Path, weights, labels_path: Path):
    pred = pd.read_csv(pred_path, dtype={"id": str})
    truth = pd.read_parquet(labels_path, columns=["split", "dataset", "id", "target_label"],
                            filters=[("split", "==", "test")])
    truth["id"] = truth["id"].astype(str)
    results = {}
    for ds in DATASETS:
        z = truth[truth.dataset == ds].merge(pred[pred.dataset == ds], on=["dataset", "id"],
                                             how="outer", validate="one_to_one", indicator=True)
        if not z["_merge"].eq("both").all():
            raise ValueError(f"{ds}: test truth/prediction IDs differ")
        y, s = z["target_label"].to_numpy(int), z["P_pre"].to_numpy(float)
        tau = float(weights[f"{ds}_threshold"])
        results[ds] = {"n": int(len(y)), "threshold": tau, "AP": float(average_precision_score(y, s)),
                       "AUROC": float(roc_auc_score(y, s)), "MCC": float(matthews_corrcoef(y, s >= tau))}
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--weights", type=Path, required=True, help="step 6 weights .npz")
    ap.add_argument("--matrix-dir", type=Path, required=True, help="step 4 output (*_test_pqve_34.npz)")
    ap.add_argument("--labels", type=Path, required=True, help="frozen inputs.parquet")
    ap.add_argument("--output-dir", type=Path, required=True)
    args = ap.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise FileExistsError(f"output directory must be empty: {out}")
    weights = np.load(args.weights.resolve(), allow_pickle=False)
    pred_path, digest = score_phase(weights, args.matrix_dir.resolve(), out)
    (out / "score_lock.json").write_text(json.dumps(
        {"phase": "scored_without_test_labels", "predictions_sha256": digest,
         "weights_sha256": sha(args.weights)}, indent=2) + "\n", encoding="utf-8")
    if sha(pred_path) != digest:
        raise RuntimeError("prediction hash changed; refusing to read test labels")
    results = evaluate_phase(pred_path, weights, args.labels.resolve())
    ok = True
    for ds in DATASETS:
        for m in ("AP", "AUROC", "MCC"):
            got, want = round(results[ds][m], 5), REPORT[ds][m]
            match = abs(got - want) < 5e-6
            ok &= match
            results[ds][f"{m}_report"], results[ds][f"{m}_matches_report"] = want, bool(match)
            print(f"{ds} {m}: got {got:.5f} report {want:.5f} {'OK' if match else 'DIFFERENT'}")
    (out / "test_metrics.json").write_text(json.dumps(
        {"model": "PQVE (P_pre)", "datasets": results, "all_match_report": bool(ok)}, indent=2) + "\n", encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
