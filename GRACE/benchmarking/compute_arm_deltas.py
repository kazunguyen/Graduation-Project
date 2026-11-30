"""Paired group-bootstrap deltas between GRACE arms on the test split.

Reads the per-ID test scores of the arms from benchmark_results.json (written by benchmark_grace_arms.ipynb) and
the frozen test labels / groups from inputs.parquet, and writes arm_deltas.json:

  * delta_M(A, B) = M(A) - M(B) for M in AP, AUROC, MCC, with a 95% percentile CI from a paired group
    bootstrap (5,000 draws, seed 20261117, groups = commit for Devign and file for ReVeal). MCC of each arm
    uses that arm's registered threshold, the same one the benchmark uses.
  * the prediction-change rate of B2-flip and B2-rep against B2 at the registered B2 threshold, and their
    difference.

Run from the repository root:
    python GRACE/benchmarking/compute_arm_deltas.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, matthews_corrcoef, roc_auc_score

REPO = Path(__file__).resolve().parents[2]
BENCHMARK = REPO / "GRACE/benchmarking/output/benchmark_results.json"
LABELS = REPO / "ext20-reproduction/GRACE-summary/grace-notebook-experiments/runs/grace-research-offline-v2/inputs.parquet"
OUTPUT = REPO / "GRACE/benchmarking/output/arm_deltas.json"
DATASETS = ("devign", "reveal")
METRICS = ("AP", "AUROC", "MCC")
DRAWS, SEED = 5000, 20261117

# (id, A, B); an arm is (name, seed)
PAIRS = [
    ("B2_vs_B0", ("B2", 42), ("B0", 42)),
    ("B2_vs_B2-rand", ("B2", 42), ("B2-rand", 42)),
    ("B2-nolabel_vs_B1", ("B2-nolabel", 42), ("B1", 42)),
    ("B2-labelonly_vs_B1", ("B2-labelonly", 42), ("B1", 42)),
    ("B2-labelonly_vs_B2", ("B2-labelonly", 42), ("B2", 42)),
    ("B1_vs_B0", ("B1", 42), ("B0", 42)),
    ("B1_vs_B1-shuf", ("B1", 42), ("B1-shuf", 42)),
    ("B1-full_vs_B1", ("B1-full", 42), ("B1", 42)),
    ("B2_vs_B1", ("B2", 42), ("B1", 42)),
]
CHANGE_ARMS = ("B2-flip", "B2-rep")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def group_draws(groups, draws, seed):
    unique, inverse = np.unique(groups, return_inverse=True)
    rng = np.random.default_rng(seed)
    return np.asarray([np.bincount(rng.integers(0, len(unique), len(unique)), minlength=len(unique))[inverse]
                       for _ in range(draws)], dtype=np.int32)


def metrics(y, s, tau):
    return {"AP": float(average_precision_score(y, s)), "AUROC": float(roc_auc_score(y, s)),
            "MCC": float(matthews_corrcoef(y, s >= tau))}


def arm_draws(task):
    """Metrics of one arm on every bootstrap draw (valid draws only, same for all arms)."""
    y, groups, score, tau = task
    out = {k: [] for k in METRICS}
    for w in group_draws(groups, DRAWS, SEED):
        ix = np.repeat(np.arange(len(w)), w)
        if len(ix) == 0 or np.unique(y[ix]).size < 2:
            continue
        m = metrics(y[ix], score[ix], tau)
        for k in METRICS:
            out[k].append(m[k])
    return {k: np.asarray(v) for k, v in out.items()}


def ci(a):
    return np.percentile(a, [2.5, 97.5]).tolist()


def load_scores(bench, arm, seed, ds):
    entries = [e for e in bench["arms"][arm] if e["dataset"] == ds and e["split"] == "test" and int(e["seed"]) == seed]
    if len(entries) != 1:
        raise ValueError(f"expected one benchmark entry for {arm}/{ds}/test/{seed}")
    e = entries[0]
    return {str(r["id"]): float(r["score"]) for r in e["predictions"]}, e["metrics"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--benchmark-results", type=Path, default=BENCHMARK)
    ap.add_argument("--labels", type=Path, default=LABELS, help="frozen inputs.parquet (test labels and groups)")
    ap.add_argument("--output", type=Path, default=OUTPUT)
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = ap.parse_args()
    bench = json.loads(args.benchmark_results.read_text(encoding="utf-8"))

    arms = sorted({a for _, x, y_ in PAIRS for a in (x, y_)})
    prepared, tasks, keys = {}, [], []
    for ds in DATASETS:
        truth = pd.read_parquet(args.labels, columns=["id", "dataset", "split", "target_label", "group_id"],
                                filters=[("split", "==", "test"), ("dataset", "==", ds)])
        truth["id"] = truth["id"].astype(str)
        truth = truth.sort_values("id").reset_index(drop=True)
        y, g = truth.target_label.to_numpy(np.int8), truth.group_id.astype(str).to_numpy()
        scores, bm = {}, {}
        for arm, seed in arms + [(a, 42) for a in CHANGE_ARMS]:
            table, m = load_scores(bench, arm, seed, ds)
            if set(table) != set(truth["id"]):
                raise ValueError(f"{arm}/{ds}: benchmark IDs differ from the frozen test IDs")
            scores[(arm, seed)] = np.array([table[i] for i in truth["id"]])
            bm[(arm, seed)] = m
        prepared[ds] = (y, g, scores, bm)
        for a in arms:
            tasks.append((y, g, scores[a], float(bm[a]["threshold"])))
            keys.append((ds, a))

    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = dict(zip(keys, pool.map(arm_draws, tasks)))

    out_arms, out_pairs, out_change = {}, [], {}
    for ds in DATASETS:
        y, g, scores, bm = prepared[ds]
        out_arms[ds] = {}
        for a in arms:
            point = metrics(y, scores[a], float(bm[a]["threshold"]))
            for k in METRICS:
                if abs(point[k] - bm[a][k]) > 1e-9:
                    raise ValueError(f"{a}/{ds}: recomputed {k} {point[k]} differs from the benchmark {bm[a][k]}")
            out_arms[ds][f"{a[0]}@{a[1]}"] = {**point, "threshold": float(bm[a]["threshold"])}
    for pid, a, b in PAIRS:
        entry = {"id": pid, "A": f"{a[0]}@{a[1]}", "B": f"{b[0]}@{b[1]}", "datasets": {}}
        for ds in DATASETS:
            y, g, scores, bm = prepared[ds]
            ra, rb = results[(ds, a)], results[(ds, b)]
            pa, pb = out_arms[ds][entry["A"]], out_arms[ds][entry["B"]]
            entry["datasets"][ds] = {
                "n": int(len(y)), "groups": int(len(set(g))), "valid_bootstrap_draws": int(len(ra["AP"])),
                "A_metrics": {k: pa[k] for k in METRICS}, "B_metrics": {k: pb[k] for k in METRICS},
                "delta": {k: {"value": pa[k] - pb[k], "ci95": ci(ra[k] - rb[k])} for k in METRICS}}
        out_pairs.append(entry)

    for ds in DATASETS:
        y, g, scores, bm = prepared[ds]
        tau = float(bm[("B2", 42)]["threshold"])
        base = scores[("B2", 42)] >= tau
        changed = {a: (scores[(a, 42)] >= tau) != base for a in CHANGE_ARMS}
        rates = {a: float(changed[a].mean()) for a in CHANGE_ARMS}
        boot = {a: [] for a in CHANGE_ARMS}
        for w in group_draws(g, DRAWS, SEED):
            ix = np.repeat(np.arange(len(w)), w)
            if len(ix) == 0 or np.unique(y[ix]).size < 2:
                continue
            for a in CHANGE_ARMS:
                boot[a].append(changed[a][ix].mean())
        diff = np.asarray(boot["B2-flip"]) - np.asarray(boot["B2-rep"])
        out_change[ds] = {"threshold": tau, "n": int(len(y)),
                          **{a: {"changed": int(changed[a].sum()), "rate": rates[a], "ci95": ci(np.asarray(boot[a]))} for a in CHANGE_ARMS},
                          "delta_rate": {"value": rates["B2-flip"] - rates["B2-rep"], "ci95": ci(diff)}}

    out = {"schema": "grace_arm_deltas_v1",
           "benchmark_results_sha256": sha256(args.benchmark_results),
           "delta_definition": "delta_M(A, B) = M(A) - M(B); MCC of each arm at its registered threshold",
           "bootstrap": {"draws": DRAWS, "seed": SEED, "unit": "commit (Devign) / file (ReVeal), paired"},
           "arms": out_arms, "pairs": out_pairs,
           "prediction_change_vs_B2": {"definition": "share of test predictions that differ from B2 at the registered B2 threshold",
                                       "datasets": out_change}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    for p in out_pairs:
        for ds in DATASETS:
            d = p["datasets"][ds]["delta"]
            print(f"{p['id']:<22} {ds:<7} " + "  ".join(f"d{k} {d[k]['value']:+.4f} [{d[k]['ci95'][0]:+.4f}, {d[k]['ci95'][1]:+.4f}]" for k in METRICS))
    for ds, c in out_change.items():
        print(f"change vs B2 {ds}: flip {c['B2-flip']['changed']}  rep {c['B2-rep']['changed']}  "
              f"delta {c['delta_rate']['value']:+.4f} [{c['delta_rate']['ci95'][0]:+.4f}, {c['delta_rate']['ci95'][1]:+.4f}]")
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
