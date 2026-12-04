#!/usr/bin/env python3
"""Lock the validation threshold of one (arm, dataset) into output/b3v2/thresholds_v2.json.

Mirrors shared/kaggle_workflow/lock_thresholds.py for a single-dataset bundle: the validation output must
be complete, come from the staged bundle, cover every frozen validation ID, and its records must match the
run manifest. tau = argmax MCC on the 0.01..0.99 grid (ties: closest to 0.5, then smaller).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
GRACE = HERE.parent
WF = GRACE / "shared/kaggle_workflow"
sys.path[:0] = [str(WF)]

from lock_thresholds import select_threshold  # noqa: E402
from workflow_io import digest, frozen_labels, index, key, prompt_set, read_json, write_json  # noqa: E402

FREEZE = GRACE / "output/research_freeze_20261101"
THRESHOLDS = GRACE / "output/b3v2/thresholds_v2.json"
SEED = 42


def lock(arm: str, dataset: str, output: Path, bundle_manifest: Path) -> float:
    manifest_sha = digest(bundle_manifest)
    basis = read_json(bundle_manifest)
    status = read_json(output / "status.json")
    if (basis["arm"], basis["split"]) != (arm, "validation") or status != {
            "state": "complete", "bundle_manifest_sha256": manifest_sha}:
        raise ValueError("validation output must be complete and from the staged bundle")
    group = f"seed_{SEED}/{dataset}/validation"
    path = output / group / "records.jsonl"
    archived = read_json(path.with_name("run_manifest.json"))
    records = index(path)
    targets = frozen_labels(FREEZE, dataset, "validation")
    if (records.keys() != targets.keys() or archived["records_sha256"] != digest(path)
            or prompt_set(records) != basis["groups"][group]["prompt_set_sha256"]):
        raise ValueError("validation census or hash mismatch")
    values = [(targets[u]["label"], r["s"]) for u, r in records.items()
              if r.get("valid") is True and r["bundle_manifest_sha256"] == manifest_sha]
    if len(values) != len(targets):
        raise ValueError(f"only {len(values)} of {len(targets)} valid records from this bundle")
    tau, mcc = select_threshold(values)
    registry = read_json(THRESHOLDS) if THRESHOLDS.exists() else {"thresholds": {}, "sources": {}}
    name = key(dataset, arm, SEED)
    if name in registry["thresholds"] and registry["thresholds"][name] != tau:
        raise ValueError(f"{name} already locked at {registry['thresholds'][name]}")
    registry["thresholds"][name] = tau
    registry["sources"][name] = {"mcc_validation": mcc, "n": len(values), "records_sha256": digest(path),
                                 "bundle_manifest_sha256": manifest_sha}
    write_json(THRESHOLDS, registry)
    return tau


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("arm")
    ap.add_argument("dataset", choices=("devign", "reveal"))
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--bundle-manifest", type=Path, required=True)
    a = ap.parse_args()
    print(json.dumps({"arm": a.arm, "dataset": a.dataset,
                      "tau": lock(a.arm, a.dataset, a.output, a.bundle_manifest)}))
