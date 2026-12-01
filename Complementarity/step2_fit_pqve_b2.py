"""PQVE and PQVE-B2: the paired meta-models of the added-value question, label-free test scoring.

PQVE     the 34 SRC-34 columns.
PQVE-B2  the same 34 columns plus four columns made from the B2 score s (value, valid flag, value x p_gate,
          value - p_gate; p_gate is SRC-34 column 6).
Both are fitted on the validation split with the PQVE recipe (StandardScaler + L2 logistic regression, C from
{0.001, 0.01, 0.05, 0.1, 1.0} by pooled grouped 3-fold OOF AP, same folds, MCC threshold from the OOF probabilities,
final fit on all validation rows). Each model keeps its own threshold. When the B2 score is missing PQVE-B2 uses the
PQVE probability of that row (symmetric fallback). The refitted PQVE is checked against PQVE's own frozen test predictions. No test
label is read; CPU seconds of the fit and of predicting 1,000 rows are recorded.

Run (WSL, from the repository root):

    python Complementarity/step2_fit_pqve_b2.py --output-dir Complementarity/output/pqve_b2
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import utils as U  # noqa: E402


def design(X, s, p_gate):
    valid = np.isfinite(s)
    return np.column_stack([X, U.expert_features(np.where(valid, s, 0.5), valid, p_gate)]), valid


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--output-dir", type=Path, required=True, help="must be new or empty")
    ap.add_argument("--pqve-predictions", type=Path, default=U.REPO / "PQVE/output/test/frozen_test_predictions.csv")
    ap.add_argument("--pqve-weights", type=Path, default=U.REPO / "PQVE/output/model/pqve_weights.npz")
    args = ap.parse_args()
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise FileExistsError(f"output directory must be empty: {out}")
    pqve = pd.read_csv(args.pqve_predictions, dtype={"id": str}).set_index(["dataset", "id"])["P_pre"]  # column name in PQVE's frozen predictions file
    weights = np.load(args.pqve_weights, allow_pickle=False)

    frames, summary = [], {}
    for ds in U.DATASETS:
        ids_v, y_v, g_v = U.labels(ds, "validation")
        ids_x, Xv = U.x34(ds, "validation")
        ids_t, Xt = U.x34(ds, "test")
        if not np.array_equal(ids_x, ids_v):
            raise ValueError(f"{ds}: SRC-34 validation IDs differ from the frozen label table")
        s_v, s_t = U.b2_scores(ds, "validation", ids_v), U.b2_scores(ds, "test", ids_t)
        Zv, valid_v = design(Xv, s_v, Xv[:, U.P_GATE_COLUMN])
        Zt, valid_t = design(Xt, s_t, Xt[:, U.P_GATE_COLUMN])

        with U.Timer() as fit_pre:
            m_pre, C_pre, tau_pre, oof_pre, ap_pre = U.fit_meta(Xv, y_v, g_v)
        with U.Timer() as fit_post:
            m_post, C_post, tau_post, oof_post, ap_post = U.fit_meta(Zv, y_v, g_v)
        with U.Timer() as pred_pre:
            for _ in range(5):
                m_pre.predict_proba(Xt[:1000])
        with U.Timer() as pred_post:
            for _ in range(5):
                m_post.predict_proba(Zt[:1000])
        p_pre, p_post = m_pre.predict_proba(Xt)[:, 1], m_post.predict_proba(Zt)[:, 1]
        p_post = np.where(valid_t, p_post, p_pre)

        ref = pqve.loc[ds].reindex(ids_t).to_numpy(float)
        reproduction = {"max_abs_diff_vs_PQVE_frozen_predictions": float(np.max(np.abs(p_pre - ref))),
                        "C_equals_PQVE": bool(C_pre == float(weights[f"{ds}_C"])),
                        "tau_equals_PQVE": bool(abs(tau_pre - float(weights[f"{ds}_threshold"])) < 1e-9)}
        summary[ds] = {
            "n_validation": int(len(y_v)), "invalid_B2_test_rows": int((~valid_t).sum()),
            "PQVE": {"columns": int(Xv.shape[1]), "C": C_pre, "tau": tau_pre, "OOF_AP_by_C": {str(c): v for c, v in ap_pre.items()},
                      "fit_cpu_seconds": fit_pre.cpu, "fit_wall_seconds": fit_pre.wall,
                      "predict_1000_cpu_seconds": pred_pre.cpu / 5, "predict_1000_wall_seconds": pred_pre.wall / 5},
            "PQVE-B2": {"columns": int(Zv.shape[1]), "C": C_post, "tau": tau_post, "OOF_AP_by_C": {str(c): v for c, v in ap_post.items()},
                          "fit_cpu_seconds": fit_post.cpu, "fit_wall_seconds": fit_post.wall,
                          "predict_1000_cpu_seconds": pred_post.cpu / 5, "predict_1000_wall_seconds": pred_post.wall / 5},
            "PQVE_reproduces_frozen_predictions": reproduction}
        if reproduction["max_abs_diff_vs_PQVE_frozen_predictions"] > 1e-9 or not (reproduction["C_equals_PQVE"] and reproduction["tau_equals_PQVE"]):
            raise RuntimeError(f"{ds}: the refitted PQVE does not reproduce PQVE's frozen predictions ({reproduction})")
        frames.append(pd.DataFrame({"dataset": ds, "split": "validation", "id": ids_v, "PQVE": oof_pre, "PQVE-B2": oof_post}))
        frames.append(pd.DataFrame({"dataset": ds, "split": "test", "id": ids_t, "PQVE": p_pre, "PQVE-B2": p_post}))
        print(f"{ds}: PQVE C={C_pre} tau={tau_pre:.2f} | PQVE-B2 C={C_post} tau={tau_post:.2f} | "
              f"PQVE max diff vs frozen predictions {reproduction['max_abs_diff_vs_PQVE_frozen_predictions']:.2e}", flush=True)
    scores = out / "pqve_b2_scores.csv"
    pd.concat(frames, ignore_index=True).to_csv(scores, index=False, float_format="%.17g")
    (out / "pqve_b2_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    lock = {"phase": "scored_without_test_labels", "predictions_sha256": U.sha256(scores),
            "summary_sha256": U.sha256(out / "pqve_b2_summary.json"),
            "note": "validation rows hold the OOF probabilities used to choose each model's threshold",
            "pqve_predictions_sha256": U.sha256(args.pqve_predictions), "pqve_weights_sha256": U.sha256(args.pqve_weights),
            "srcs34_matrix_manifest_sha256": U.sha256(U.X34_DIR / "manifest.json")}
    (out / "score_lock.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {scores}, pqve_b2_summary.json and score_lock.json (no test labels were read)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
