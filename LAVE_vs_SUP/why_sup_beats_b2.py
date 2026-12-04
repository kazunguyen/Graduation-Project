"""Why does SUP-LR beat B2? Diagnostics on the test split (no model is refitted; frozen scores only).

Checks, per dataset (the commit view exists only for Devign):
  1. AUROC of B2, SUP-LR and of two label-free "shortcut" predictors: the label of the retrieved donor (what a GRACE
     demonstration shows) and the positive rate of the function's own commit in the train split.
  2. AUROC of B2 and SUP-LR split by whether the test function's commit also occurs in train.
  3. Per project (FFmpeg/QEMU; Debian/Chromium) AUROC and positive rate.
  4. Rank correlation between the two score vectors.
Run (WSL, repository root): python LAVE_vs_SUP/why_sup_beats_b2.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.metrics import roc_auc_score

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "evaluating"))
import common as ev  # noqa: E402

FREEZE = REPO / "GRACE/output/research_freeze_20261101"


def auc(y, s):
    return float(roc_auc_score(y, s)) if len(set(y)) == 2 else float("nan")


def boot_delta(y, g, a, b, draws=2000):
    w_all = ev.group_draws(g, draws, ev.SEED)
    out = []
    for w in w_all:
        ix = np.repeat(np.arange(len(w)), w)
        if len(set(y[ix])) < 2:
            continue
        out.append(roc_auc_score(y[ix], a[ix]) - roc_auc_score(y[ix], b[ix]))
    return float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))


def main() -> int:
    truth = pd.read_parquet(ev.LABELS, filters=[("split", "==", "test")])
    truth["id"] = truth["id"].astype(str)
    b2 = pd.read_csv(REPO / "LAVE/output/test/frozen_test_predictions.csv", dtype={"id": str})[["id", "B2"]]
    anc = pd.read_csv(REPO / "Complementarity/output/anchors/anchor_scores.csv", dtype={"id": str})
    anc = anc[(anc.split == "test") & (anc.arm == "SUP-LR") & (anc.seed == 42)][["id", "score"]].rename(columns={"score": "SUP"})
    report = {}
    for ds in ev.DATASETS:
        t = truth[truth.dataset == ds].merge(b2, on="id").merge(anc, on="id")
        man = pd.read_json(FREEZE / ds / "test_manifest.jsonl", lines=True)[["id", "project", "commit_id"]]
        t = t.merge(man, on="id")
        tr = pd.read_json(FREEZE / ds / "train_manifest.jsonl", lines=True)
        y = t.target_label.to_numpy(int)
        t["donor_y"] = t.donor_label.astype(float)
        r = {"n": len(t), "pos_rate": float(y.mean()),
             "AUROC": {"B2": auc(y, t.B2), "SUP-LR": auc(y, t.SUP), "donor_label": auc(y, t.donor_y)},
             "spearman_B2_SUP": float(spearmanr(t.B2, t.SUP)[0])}
        r["corr_B2_with_donor_label"] = float(spearmanr(t.B2, t.donor_y)[0])
        r["corr_SUP_with_donor_label"] = float(spearmanr(t.SUP, t.donor_y)[0])
        # project view
        r["per_project"] = {}
        for p, f in t.groupby("project"):
            r["per_project"][str(p)] = {"n": len(f), "pos_rate": float(f.target_label.mean()),
                                        "AUROC_B2": auc(f.target_label, f.B2), "AUROC_SUP": auc(f.target_label, f.SUP)}
        # project prior as a predictor
        prior = tr.groupby("project").label.mean()
        r["AUROC"]["project_prior"] = auc(y, t.project.map(prior).to_numpy(float))
        # commit view (Devign only)
        if tr.commit_id.notna().any():
            rate = tr.groupby("commit_id").label.agg(["mean", "size"])
            seen = t.commit_id.isin(rate.index)
            r["share_test_commit_seen_in_train"] = float(seen.mean())
            pure = ((rate["mean"] == 0) | (rate["mean"] == 1))
            r["train_commits"] = {"n": int(len(rate)), "label_pure_share": float(pure.mean()),
                                  "share_of_rows_in_multi_row_commits": float((tr.commit_id.map(rate["size"]) > 1).mean())}
            s_commit = t.commit_id.map(rate["mean"]).to_numpy(float)
            r["AUROC_commit_prior_on_seen"] = auc(y[seen], s_commit[seen])
            r["strata"] = {}
            for name, m in (("commit_seen_in_train", seen.to_numpy()), ("commit_unseen", ~seen.to_numpy())):
                f = t[m]
                yy, g = f.target_label.to_numpy(int), f.commit_id.astype(str).to_numpy()
                lo, hi = boot_delta(yy, g, f.SUP.to_numpy(float), f.B2.to_numpy(float))
                r["strata"][name] = {"n": int(m.sum()), "pos_rate": float(yy.mean()), "AUROC_B2": auc(yy, f.B2),
                                     "AUROC_SUP": auc(yy, f.SUP), "dAUROC_SUP_minus_B2": auc(yy, f.SUP) - auc(yy, f.B2),
                                     "ci95": [lo, hi],
                                     "AUROC_donor_label": auc(yy, f.donor_y)}
        report[ds] = r
        print(json.dumps({ds: r}, indent=1, ensure_ascii=False), flush=True)
    out = Path(__file__).resolve().parent / "results" / "why_sup_beats_b2.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
