"""LAVE - SUP-LR and LAVE - SUP-MLP: delta AP, AUROC and MCC with a 95% paired group-bootstrap CI.

Question: does LAVE (149 columns) beat the supervised anchors on their own? The anchors (SUP-LR, SUP-MLP) are the
frozen-CodeT5 classifiers fitted on the donor bank in Complementarity/ (seeds 42, 43, 44; SUP-LR is deterministic).
Everything else follows evaluating/common.py: delta = M(A) - M(B); MCC of each model at its own validation-selected
threshold; 5,000 paired bootstrap draws over commit (Devign) / file (ReVeal) groups, seed 20261117. The frozen
prediction files' SHA-256 are checked against their locks before any test label is read.

Run (WSL, from the repository root):
    source ~/venv-lave/bin/activate
    python LAVE_vs_SUP/lave_vs_sup.py
Writes LAVE_vs_SUP/results/lave_vs_sup.json and LAVE_vs_SUP/results/summary.md.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "evaluating"))

import common as ev  # noqa: E402

ANCHORS = ("SUP-LR", "SUP-MLP")
SEEDS = (42, 43, 44)


def load_anchors(anchor_dir: Path):
    lock = json.loads((anchor_dir / "score_lock.json").read_text(encoding="utf-8"))
    path = anchor_dir / "anchor_scores.csv"
    if ev.sha256(path) != lock["predictions_sha256"]:
        raise RuntimeError("anchor_scores.csv changed since it was frozen; refusing to read test labels")
    summary = json.loads((anchor_dir / "anchor_summary.json").read_text(encoding="utf-8"))
    frame = pd.read_csv(path, dtype={"id": str})
    return frame[frame.split == "test"], summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--step7-dir", type=Path, default=REPO / "LAVE/output/test")
    ap.add_argument("--pqve-dir", type=Path, default=REPO / "PQVE/output/test")
    ap.add_argument("--pqve-weights", type=Path, default=REPO / "PQVE/output/model/pqve_weights.npz")
    ap.add_argument("--anchor-dir", type=Path, default=REPO / "Complementarity/output/anchors")
    ap.add_argument("--labels", type=Path, default=ev.LABELS)
    ap.add_argument("--output-dir", type=Path, default=Path(__file__).resolve().parent / "results")
    args = ap.parse_args()

    # LAVE (P_post) scores and threshold, with the step-7 hash checks (the second model of the spec is unused).
    spec = ev.Comparison(name="lave_vs_sup", title="LAVE - SUP", a=("step7", "P_post"), b=("pqve", "P_pre"))
    frames, taus, lock7, _ = ev.load_scores(spec, args.step7_dir.resolve(), None, args.pqve_dir.resolve(),
                                            args.pqve_weights.resolve(), args.labels.resolve())
    lave = frames["step7"]
    anchors, a_sum = load_anchors(args.anchor_dir.resolve())

    results = {}
    for ds in ev.DATASETS:
        truth = pd.read_parquet(args.labels, columns=["id", "dataset", "split", "target_label", "group_id"],
                                filters=[("split", "==", "test"), ("dataset", "==", ds)])
        truth["id"] = truth["id"].astype(str)
        base = truth[["id", "target_label", "group_id"]].merge(
            lave[lave.dataset == ds][["id", "P_post"]], on="id", validate="one_to_one").sort_values("id")
        if len(base) != len(truth):
            raise ValueError(f"{ds}: test truth/LAVE ID mismatch")
        y, g = base.target_label.to_numpy(np.int8), base.group_id.astype(str).to_numpy()
        s_lave, tau_lave = base.P_post.to_numpy(float), taus[("step7", "P_post")][ds]
        results[ds] = {"n": int(len(y)), "groups": int(len(set(g))), "tau_LAVE": tau_lave, "comparisons": {}}
        for arm in ANCHORS:
            per_seed, first = {}, None
            for seed in SEEDS:
                f = anchors[(anchors.dataset == ds) & (anchors.arm == arm) & (anchors.seed == seed)]
                s = f.set_index("id")["score"].reindex(base.id).to_numpy(float)
                if np.isnan(s).any():
                    raise ValueError(f"{ds} {arm} seed {seed}: missing test scores")
                tau = a_sum[ds]["arms"][f"{arm}|{seed}"]["tau"]
                if first is not None and np.array_equal(s, first[0]) and tau == first[1]:
                    per_seed[str(seed)] = {"same_scores_as_seed": SEEDS[0]}
                    continue
                r = ev.paired_delta(y, g, s_lave, s, tau_lave, tau)
                per_seed[str(seed)] = {"tau_B": tau, **r}
                first = first or (s, tau)
                d = r["delta"]
                print(f"{ds} LAVE - {arm} seed {seed}: " + "  ".join(
                    f"d{k} {d[k]['value']:+.4f} [{d[k]['ci95'][0]:+.4f}, {d[k]['ci95'][1]:+.4f}]" for k in ev.METRICS), flush=True)
            results[ds]["comparisons"][arm] = per_seed

    out = {"definition": "delta = M(LAVE) - M(SUP anchor); MCC of each model at its own validation-selected threshold",
           "bootstrap": {"draws": ev.DRAWS, "seed": ev.SEED, "unit": "commit (Devign) / file (ReVeal), paired"},
           "lave_predictions_sha256": lock7["predictions_sha256"], "datasets": results}
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "lave_vs_sup.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def cell(d):
        return f"{d['value']:+.4f} [{d['ci95'][0]:+.4f}; {d['ci95'][1]:+.4f}]"

    lines = ["# LAVE so với các bộ phân loại có giám sát (SUP)", "",
             "Δ = M(LAVE) − M(SUP); CI 95% bằng bootstrap ghép cặp theo nhóm (5.000 lượt, seed 20261117); "
             "mỗi mô hình ở ngưỡng riêng chọn trên validation.", "",
             "| Tập | So sánh | AUROC(SUP) | MCC(SUP) | ΔAP | ΔAUROC | ΔMCC |", "|---|---|---|---|---|---|---|"]
    for ds in ev.DATASETS:
        for arm in ANCHORS:
            for seed, r in results[ds]["comparisons"][arm].items():
                if "delta" not in r:
                    continue
                d = r["delta"]
                lines.append(f"| {ds} | LAVE − {arm} (seed {seed}) | {r['B']['AUROC']:.4f} | {r['B']['MCC']:.4f} | "
                             f"{cell(d['AP'])} | {cell(d['AUROC'])} | {cell(d['MCC'])} |")
    (args.output_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
