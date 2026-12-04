"""Paired group-bootstrap deltas for two comparisons that benchmark_results.json does not cover.

  1. B2 - B2-nocpg: GRACE with the graph vs the same prompt without the node and edge lists (the demo is kept),
     the graph-removal comparison of the GRACE paper. B2-nocpg is read from its own records (GRACE/B2s/B2-nocpg).
  2. B2 - constant and B0 - constant: GRACE and the code-only prompt vs the two constant classifiers that predict
     "vulnerable" or "non-vulnerable" for every function. Their AP, AUROC and MCC follow from the labels alone
     (AP = share of vulnerable functions, AUROC = 0.5, MCC = 0); F1 is added because the GRACE paper reports it.

Same bootstrap as compute_arm_deltas.py (5,000 draws, seed 20261117, groups = commit for Devign and file for
ReVeal, paired). delta_M(A, B) = M(A) - M(B). MCC and F1 of an LLM arm use that arm's validation threshold:
benchmark_results.json for B2 and B0, the locked threshold of B2-nocpg for B2-nocpg.

Run from the repository root:
    python GRACE/benchmarking/compute_constant_nocpg.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, f1_score, matthews_corrcoef, roc_auc_score

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compute_arm_deltas as cad  # noqa: E402

REPO = cad.REPO
NOCPG = {"devign": REPO / "GRACE/B2s/B2-nocpg/kaggle_test_output/devign/b2_nocpg_devign_test/devign/test/records.jsonl",
         "reveal": REPO / "GRACE/B2s/B2-nocpg/kaggle_test_output/reveal/b2_nocpg_reveal_test/reveal/test/records.jsonl"}
NOCPG_TAU = {ds: REPO / f"GRACE/B2s/B2-nocpg/validation_outputs/{ds}/b2_nocpg_{ds}_validation/{ds}/validation/thresholds.json"
             for ds in cad.DATASETS}
OUTPUT = REPO / "GRACE/benchmarking/output/constant_nocpg_deltas.json"
METRICS = ("AP", "AUROC", "MCC", "F1")
# (id, A, B): A and B are system names
PAIRS = [("B2_vs_B2-nocpg", "B2", "B2-nocpg"),
         ("B2_vs_all-vulnerable", "B2", "all-vulnerable"), ("B2_vs_all-non-vulnerable", "B2", "all-non-vulnerable"),
         ("B0_vs_all-vulnerable", "B0", "all-vulnerable"), ("B0_vs_all-non-vulnerable", "B0", "all-non-vulnerable")]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


def point(y, score, pred):
    return {"AP": float(average_precision_score(y, score)), "AUROC": float(roc_auc_score(y, score)),
            "MCC": float(matthews_corrcoef(y, pred)), "F1": float(f1_score(y, pred, zero_division=0))}


def system_draws(task):
    y, groups, score, pred = task
    out = {k: [] for k in METRICS}
    for w in cad.group_draws(groups, cad.DRAWS, cad.SEED):
        ix = np.repeat(np.arange(len(w)), w)
        if len(ix) == 0 or np.unique(y[ix]).size < 2:
            continue
        m = point(y[ix], score[ix], pred[ix])
        for k in METRICS:
            out[k].append(m[k])
    return {k: np.asarray(v) for k, v in out.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--benchmark-results", type=Path, default=cad.BENCHMARK)
    ap.add_argument("--labels", type=Path, default=cad.LABELS)
    ap.add_argument("--output", type=Path, default=OUTPUT)
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = ap.parse_args()
    bench = json.loads(args.benchmark_results.read_text(encoding="utf-8"))

    prepared, tasks, keys = {}, [], []
    for ds in cad.DATASETS:
        truth = pd.read_parquet(args.labels, columns=["id", "dataset", "split", "target_label", "group_id"],
                                filters=[("split", "==", "test"), ("dataset", "==", ds)])
        truth["id"] = truth["id"].astype(str)
        truth = truth.sort_values("id").reset_index(drop=True)
        ids = list(truth["id"])
        y, g = truth.target_label.to_numpy(np.int8), truth.group_id.astype(str).to_numpy()
        systems = {}
        for arm in ("B2", "B0"):
            table, m = cad.load_scores(bench, arm, 42, ds)
            if set(table) != set(ids):
                raise ValueError(f"{arm}/{ds}: benchmark IDs differ from the frozen test IDs")
            s = np.array([table[i] for i in ids])
            systems[arm] = (s, s >= float(m["threshold"]), float(m["threshold"]))
        records = {}
        for line in NOCPG[ds].open(encoding="utf-8"):
            r = json.loads(line)
            records[str(r["id"])] = float(r["s"])
        if set(records) != set(ids):
            raise ValueError(f"B2-nocpg/{ds}: record IDs differ from the frozen test IDs")
        tau = float(json.loads(NOCPG_TAU[ds].read_text(encoding="utf-8"))["tau"])
        s = np.array([records[i] for i in ids])
        systems["B2-nocpg"] = (s, s >= tau, tau)
        systems["all-vulnerable"] = (np.ones(len(y)), np.ones(len(y), dtype=bool), None)
        systems["all-non-vulnerable"] = (np.zeros(len(y)), np.zeros(len(y), dtype=bool), None)
        prepared[ds] = (y, g, systems)
        for name, (score, pred, _) in systems.items():
            tasks.append((y, g, score, pred))
            keys.append((ds, name))

    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        draws = dict(zip(keys, pool.map(system_draws, tasks)))

    out_systems, out_pairs = {}, []
    for ds in cad.DATASETS:
        y, g, systems = prepared[ds]
        out_systems[ds] = {"n": int(len(y)), "groups": int(len(set(g))), "vulnerable": int(y.sum()),
                           "prevalence": float(y.mean())}
        for name, (score, pred, tau) in systems.items():
            out_systems[ds][name] = {**point(y, score, pred), "threshold": tau}
        ref = cad.load_scores(bench, "B2", 42, ds)[1]
        for k in ("AP", "AUROC", "MCC"):
            if abs(out_systems[ds]["B2"][k] - ref[k]) > 1e-9:
                raise ValueError(f"B2/{ds}: recomputed {k} differs from the benchmark")
    for pid, a, b in PAIRS:
        entry = {"id": pid, "A": a, "B": b, "datasets": {}}
        for ds in cad.DATASETS:
            ra, rb = draws[(ds, a)], draws[(ds, b)]
            pa, pb = out_systems[ds][a], out_systems[ds][b]
            entry["datasets"][ds] = {
                "valid_bootstrap_draws": int(len(ra["AP"])),
                "A_metrics": {k: pa[k] for k in METRICS}, "B_metrics": {k: pb[k] for k in METRICS},
                "delta": {k: {"value": pa[k] - pb[k], "ci95": cad.ci(ra[k] - rb[k])} for k in METRICS}}
        out_pairs.append(entry)

    out = {"schema": "grace_constant_nocpg_deltas_v1",
           "benchmark_results_sha256": sha256(args.benchmark_results),
           "inputs": {"B2-nocpg_test_records": {ds: {"path": str(NOCPG[ds].relative_to(REPO)).replace("\\", "/"),
                                                      "sha256": sha256(NOCPG[ds])} for ds in cad.DATASETS},
                      "B2-nocpg_threshold": {ds: str(NOCPG_TAU[ds].relative_to(REPO)).replace("\\", "/")
                                             for ds in cad.DATASETS}},
           "delta_definition": "delta_M(A, B) = M(A) - M(B); MCC and F1 at each system's own threshold; constants predict one label",
           "bootstrap": {"draws": cad.DRAWS, "seed": cad.SEED, "unit": "commit (Devign) / file (ReVeal), paired"},
           "systems": out_systems, "pairs": out_pairs}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    for ds in cad.DATASETS:
        print(ds, {n: {k: round(v, 4) for k, v in m.items() if k in METRICS} for n, m in out_systems[ds].items()
                   if isinstance(m, dict) and "AP" in m})
    for p in out_pairs:
        for ds in cad.DATASETS:
            d = p["datasets"][ds]["delta"]
            print(f"{p['id']:<26} {ds:<7} " + "  ".join(
                f"d{k} {d[k]['value']:+.4f} [{d[k]['ci95'][0]:+.4f}, {d[k]['ci95'][1]:+.4f}]" for k in METRICS))
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
