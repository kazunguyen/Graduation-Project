"""SUP-LR - B2 on Devign test, split by whether the function's commit also appears in the train split.

The official Devign split is random by function, not by commit, so many test functions share a commit with train
functions. This script repeats the SUP-LR - B2 comparison (sup_lr_vs_b2.py) separately on
    seen:   test functions whose commit_id also occurs in the frozen train manifest
    unseen: the remaining test functions
with the same scores, thresholds and paired group bootstrap (5,000 draws, seed 20261117, groups = commit) as
common.py. ReVeal is reported as not checkable: its frozen manifests carry no commit_id.
Run (from the repository root):
    python evaluating/model_comparison/sup_lr_vs_b2_by_commit.py [--output-dir DIR]
Writes <output-dir>/sup_lr_vs_b2_by_commit.json (default evaluating/results/pen1/model_comparison/).
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import DRAWS, LABELS, METRICS, REPO, SEED, Comparison, load_scores, paired_delta  # noqa: E402

FREEZE = REPO / "GRACE/output/research_freeze_20261101"
SPEC = Comparison(name="sup_lr_vs_b2_by_commit", title="SUP-LR - B2 by commit overlap with train",
                  a=("sup", "SUP_LR"), b=("step7", "B2"), section="model_comparison")


def manifest(ds: str, split: str) -> list[dict]:
    with (FREEZE / ds / f"{split}_manifest.jsonl").open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def main() -> int:
    ap = argparse.ArgumentParser(description=SPEC.title)
    ap.add_argument("--labels", type=Path, default=LABELS)
    ap.add_argument("--output-dir", type=Path,
                    default=Path(__file__).resolve().parents[1] / "results" / "pen1" / "model_comparison")
    args = ap.parse_args()

    frames, taus, lock7, _ = load_scores(SPEC, REPO / "LAVE/output/test", None, REPO / "PQVE/output/test",
                                         REPO / "PQVE/output/model/pqve_weights.npz", args.labels.resolve())
    out = {"comparison": SPEC.name, "title": SPEC.title, "A": "SUP_LR", "B": "B2",
           "definition": "delta = M(A) - M(B) within each subset; MCC of each model at its own validation-selected threshold",
           "bootstrap": {"draws": DRAWS, "seed": SEED, "unit": "commit, paired"},
           "predictions_sha256": lock7["predictions_sha256"], "datasets": {}}

    for ds in ("devign", "reveal"):
        train_commits = {r["commit_id"] for r in manifest(ds, "train") if r.get("commit_id")}
        test_commit = {r["id"]: r.get("commit_id") for r in manifest(ds, "test")}
        if not train_commits or not any(test_commit.values()):
            out["datasets"][ds] = {"checkable": False, "reason": "frozen manifests carry no commit_id"}
            print(f"{ds}: no commit_id in the frozen manifests; not checkable")
            continue
        truth = pd.read_parquet(args.labels, columns=["id", "dataset", "split", "target_label", "group_id"],
                                filters=[("split", "==", "test"), ("dataset", "==", ds)])
        truth["id"] = truth["id"].astype(str)
        z = truth[["id", "target_label", "group_id"]]
        for tag, (source, col) in (("A", SPEC.a), ("B", SPEC.b)):
            f = frames[source]
            z = z.merge(f[f.dataset == ds][["id", col]].rename(columns={col: tag}), on="id", validate="one_to_one")
        z = z.sort_values("id")
        if len(z) != len(truth):
            raise ValueError(f"{ds}: test truth/prediction ID mismatch")
        seen = np.array([test_commit[i] in train_commits for i in z.id])
        res = {"checkable": True, "n": int(len(z)), "seen_n": int(seen.sum()), "seen_share": float(seen.mean()),
               "tau": {"A": taus[SPEC.a][ds], "B": taus[SPEC.b][ds]}, "subsets": {}}
        for name, m in (("seen", seen), ("unseen", ~seen)):
            s = z[m]
            y, g = s.target_label.to_numpy(np.int8), s.group_id.astype(str).to_numpy()
            r = paired_delta(y, g, s.A.to_numpy(float), s.B.to_numpy(float), taus[SPEC.a][ds], taus[SPEC.b][ds])
            r.update({"n": int(len(y)), "groups": int(len(set(g))), "positive_rate": float(y.mean())})
            res["subsets"][name] = r
            print(f"{ds} {name}: n={len(y)} groups={len(set(g))}  AUROC A={r['A']['AUROC']:.4f} B={r['B']['AUROC']:.4f}  "
                  + "  ".join(f"d{k} {r['delta'][k]['value']:+.4f} [{r['delta'][k]['ci95'][0]:+.4f}, "
                              f"{r['delta'][k]['ci95'][1]:+.4f}]" for k in METRICS), flush=True)
        out["datasets"][ds] = res

    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / f"{SPEC.name}.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n",
                                                       encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
