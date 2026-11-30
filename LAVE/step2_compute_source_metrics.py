"""Recompute H3-B's 26 static code metrics from the frozen source rows.

The output keeps all 26 static columns: log_bytes and log_lines plus
24 token-derived values (log_tokens and 23 token/category counts).
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

DATASETS = ("devign", "reveal")
SPLITS = ("validation", "test")


def load_module(path: Path):
    spec = importlib.util.spec_from_file_location("h3b_features", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load H3-B feature implementation: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    repo = Path(__file__).resolve().parents[1]
    ap.add_argument("--prepared-root", type=Path, default=repo / "LAVE" / "input" / "sup_inputs",
                    help="folder written by step 1 (contains step6_lock.json)")
    ap.add_argument("--data-root", type=Path, default=repo,
                    help="base for the paths stored in the lock (the repository root)")
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--h3b-vendor", type=Path,
                    default=Path(__file__).resolve().parent / "vendor" / "h3b")
    args = ap.parse_args()
    summary = args.data_root.resolve()
    lock_path = args.prepared_root.resolve() / "step6_lock.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    sys.path.insert(0, str(args.h3b_vendor.resolve()))
    from grace_h3v2 import features
    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"schema": "lave_static_metrics_v1", "lock_sha256": sha(lock_path),
                "implementation": "GRACE-H3-BenchmarkEnsemble/grace_h3v2/features.py:numeric",
                "numeric_names": list(features.NUMERIC_NAMES), "files": {}}

    for dataset in DATASETS:
        for split in SPLITS:
            raw_spec = lock["frozen_data"]["datasets"][dataset]["raw"][split]
            raw_path = summary / raw_spec["path"]
            if sha(raw_path) != raw_spec["sha256"]:
                raise ValueError(f"Frozen raw file hash mismatch: {raw_path}")
            rows = [json.loads(line) for line in raw_path.read_text(encoding="utf-8").splitlines() if line]
            if any(r.get("dataset") != dataset or r.get("split") != split for r in rows):
                raise ValueError(f"Dataset/split mismatch in {raw_path}")
            if any("id" not in r or "func" not in r for r in rows):
                raise ValueError(f"Missing id/func in {raw_path}")
            matrix = features.numeric([{"code": r["func"]} for r in rows])
            if matrix.shape != (len(rows), 26) or not np.isfinite(matrix).all():
                raise ValueError(f"Expected finite 26-column static metrics, got {matrix.shape}")
            frame = pd.DataFrame(matrix, columns=features.NUMERIC_NAMES)
            frame.insert(0, "code_sha256", [hashlib.sha256(r["func"].encode("utf-8")).hexdigest() for r in rows])
            frame.insert(0, "id", [str(r["id"]) for r in rows])
            if frame.id.duplicated().any():
                raise ValueError(f"Duplicate IDs in {raw_path}")
            target = out / f"{dataset}_{split}_static_metrics.csv"
            frame.to_csv(target, index=False, float_format="%.9g")
            manifest["files"][f"{dataset}/{split}"] = {
                "path": target.name, "rows": len(frame), "columns": list(frame.columns),
                "raw_sha256": sha(raw_path), "output_sha256": sha(target),
                "token_derived_count": 24,
            }
            print(f"{dataset}/{split}: wrote {len(frame)} rows, 26 metrics (24 token-derived)")
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
