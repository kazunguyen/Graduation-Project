"""Paired group-bootstrap deltas for the B3 family (contrastive demo pairs) on the test split.

Works incrementally: it uses whichever B3-family arms already have a COMPLETE and verified test run in
GRACE/B3v2/evidence/results/<arm>/test/<dataset> (copied from GRACE/output/b3v2/results), and writes deltas only for pairs whose two sides are available.
Same bootstrap as GRACE/benchmarking/compute_arm_deltas.py (5,000 draws, seed 20261117, groups = commit for Devign
and file for ReVeal, paired); delta_M(A, B) = M(A) - M(B); MCC at each arm's own validation-locked threshold
(B3-swap and B3-flip inherit the B3 threshold).

Run from the repository root:
    python GRACE/B3v2/compute_b3_deltas.py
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

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "benchmarking"))
import compute_arm_deltas as cad  # noqa: E402

REPO = cad.REPO
EVID = REPO / "GRACE/B3v2/evidence"
RESULTS = EVID / "results"
LOCK = EVID / "thresholds_v2.json"
OUTPUT = EVID / "b3_deltas.json"
B3_ARMS = ("B3", "B3-nodiff", "B3-swap", "B3-flip")
THRESHOLD_FROM = {"B3": "B3", "B3-nodiff": "B3-nodiff", "B3-swap": "B3", "B3-flip": "B3"}
# (id, A, B); A or B is a B3-family arm or a benchmark arm (B0, B1, B2)
PAIRS = [("B3_vs_B2", "B3", "B2"), ("B3_vs_B0", "B3", "B0"), ("B3_vs_B1", "B3", "B1"),
         ("B3-nodiff_vs_B2", "B3-nodiff", "B2"), ("B3_vs_B3-nodiff", "B3", "B3-nodiff"),
         ("B3_vs_B3-swap", "B3", "B3-swap"), ("B3_vs_B3-flip", "B3", "B3-flip")]
M = cad.METRICS


def sha256(path: Path) -> str:
    return cad.sha256(path)


def load_arm(arm, ds, ids, lock, results):
    base = results / arm / "test" / ds / "output"
    if not (base / "status.json").exists():
        return None
    status = json.loads((base / "status.json").read_text(encoding="utf-8"))
    if status.get("state") != "complete":
        return None
    rec_path = base / f"seed_42/{ds}/test/records.jsonl"
    rows = [json.loads(line) for line in rec_path.open(encoding="utf-8")]
    if {str(r["id"]) for r in rows} != set(ids) or len(rows) != len(ids):
        raise ValueError(f"{arm}/{ds}: record IDs differ from the frozen test IDs")
    tau = float(lock["thresholds"][f"{ds}|{THRESHOLD_FROM[arm]}|42"])
    for r in rows:
        if not r.get("valid") or abs(float(r["tau"]) - tau) > 1e-12 or r["arm"] != arm:
            raise ValueError(f"{arm}/{ds}: invalid record, wrong threshold or wrong arm for id {r['id']}")
    manifests = {r["bundle_manifest_sha256"] for r in rows}
    if len(manifests) != 1:
        raise ValueError(f"{arm}/{ds}: several bundle manifests")
    table = {str(r["id"]): float(r["s"]) for r in rows}
    return {"score": np.array([table[i] for i in ids]), "tau": tau, "records": rec_path,
            "records_sha256": sha256(rec_path), "bundle_manifest_sha256": manifests.pop()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--results", type=Path, default=RESULTS, help="folder with <arm>/test/<dataset>/output/...")
    ap.add_argument("--lock", type=Path, default=LOCK, help="thresholds_v2.json")
    ap.add_argument("--output", type=Path, default=OUTPUT)
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    args = ap.parse_args()
    bench = json.loads(cad.BENCHMARK.read_text(encoding="utf-8"))
    lock = json.loads(args.lock.read_text(encoding="utf-8"))

    prepared, tasks, keys = {}, [], []
    for ds in cad.DATASETS:
        truth = pd.read_parquet(cad.LABELS, columns=["id", "dataset", "split", "target_label", "group_id"],
                                filters=[("split", "==", "test"), ("dataset", "==", ds)])
        truth["id"] = truth["id"].astype(str)
        truth = truth.sort_values("id").reset_index(drop=True)
        ids = list(truth["id"])
        y, g = truth.target_label.to_numpy(np.int8), truth.group_id.astype(str).to_numpy()
        systems = {}
        for arm in ("B0", "B1", "B2"):
            table, m = cad.load_scores(bench, arm, 42, ds)
            systems[arm] = {"score": np.array([table[i] for i in ids]), "tau": float(m["threshold"]), "source": "benchmark"}
        for arm in B3_ARMS:
            a = load_arm(arm, ds, ids, lock, args.results)
            if a:
                a["source"] = "b3v2"
                systems[arm] = a
        prepared[ds] = (y, g, systems)
        for name, s in systems.items():
            tasks.append((y, g, s["score"], s["tau"]))
            keys.append((ds, name))
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        draws = dict(zip(keys, pool.map(cad.arm_draws, tasks)))

    out_arms, out_pairs, out_change = {}, [], {}
    for ds in cad.DATASETS:
        y, g, systems = prepared[ds]
        out_arms[ds] = {}
        for name, s in systems.items():
            entry = {**cad.metrics(y, s["score"], s["tau"]), "threshold": s["tau"],
                     "positive_rate": float((s["score"] >= s["tau"]).mean())}
            if s["source"] == "b3v2":
                entry.update(records=str(s["records"].relative_to(REPO)).replace("\\", "/"),
                             records_sha256=s["records_sha256"], bundle_manifest_sha256=s["bundle_manifest_sha256"])
            out_arms[ds][name] = entry
    for pid, a, b in PAIRS:
        entry = {"id": pid, "A": a, "B": b, "datasets": {}}
        for ds in cad.DATASETS:
            y, g, systems = prepared[ds]
            if a not in systems or b not in systems:
                continue
            ra, rb = draws[(ds, a)], draws[(ds, b)]
            pa, pb = out_arms[ds][a], out_arms[ds][b]
            pos, chg = [], []
            pa_ = systems[a]["score"] >= systems[a]["tau"]
            pb_ = systems[b]["score"] >= systems[b]["tau"]
            for w in cad.group_draws(g, cad.DRAWS, cad.SEED):
                ix = np.repeat(np.arange(len(w)), w)
                if len(ix) == 0 or np.unique(y[ix]).size < 2:
                    continue
                chg.append((pa_[ix] != pb_[ix]).mean())
                pos.append((systems[a]["score"][ix] >= systems[a]["tau"]).mean()
                           - (systems[b]["score"][ix] >= systems[b]["tau"]).mean())
            pred_a = systems[a]["score"] >= systems[a]["tau"]
            pred_b = systems[b]["score"] >= systems[b]["tau"]
            entry["datasets"][ds] = {
                "n": int(len(y)), "groups": int(len(set(g))), "valid_bootstrap_draws": int(len(ra["AP"])),
                "A_metrics": {k: pa[k] for k in M}, "B_metrics": {k: pb[k] for k in M},
                "delta": {k: {"value": pa[k] - pb[k], "ci95": cad.ci(ra[k] - rb[k])} for k in M},
                "positive_rate_shift": {"value": pa["positive_rate"] - pb["positive_rate"], "ci95": cad.ci(np.asarray(pos))},
                "changed_predictions": int((pred_a != pred_b).sum()),
                "changed_rate": {"value": float((pred_a != pred_b).mean()), "ci95": cad.ci(np.asarray(chg))}}
        if entry["datasets"]:
            out_pairs.append(entry)

    out = {"schema": "grace_b3v2_deltas_v1",
           "benchmark_results_sha256": sha256(cad.BENCHMARK), "threshold_lock_sha256": sha256(args.lock),
           "delta_definition": "delta_M(A, B) = M(A) - M(B); MCC at each arm's validation-locked threshold; swap/flip inherit B3",
           "bootstrap": {"draws": cad.DRAWS, "seed": cad.SEED, "unit": "commit (Devign) / file (ReVeal), paired"},
           "available_b3_arms": {ds: [a for a in B3_ARMS if a in prepared[ds][2]] for ds in cad.DATASETS},
           "arms": out_arms, "pairs": out_pairs}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    for ds in cad.DATASETS:
        for name, m in out_arms[ds].items():
            print(f"{ds:<7} {name:<10} AP {m['AP']:.4f} AUROC {m['AUROC']:.4f} MCC {m['MCC']:+.4f} pos {m['positive_rate']:.3f}")
    for p in out_pairs:
        for ds, d in p["datasets"].items():
            dd = d["delta"]
            print(f"{p['id']:<18} {ds:<7} " + "  ".join(f"d{k} {dd[k]['value']:+.4f} [{dd[k]['ci95'][0]:+.4f}, {dd[k]['ci95'][1]:+.4f}]" for k in M)
                  + f"  pos {d['positive_rate_shift']['value']:+.3f} [{d['positive_rate_shift']['ci95'][0]:+.3f}, {d['positive_rate_shift']['ci95'][1]:+.3f}]"
                  + f"  changed {d['changed_predictions']} {d['changed_rate']['value']:.4f} [{d['changed_rate']['ci95'][0]:.4f}, {d['changed_rate']['ci95'][1]:.4f}]")
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
