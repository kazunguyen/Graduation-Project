"""Step 5 (PQVE): verify the 34-column matrices against their sources.

Rebuilds each matrix from the SUP and static files and requires an exact match; checks schema,
finiteness and ID uniqueness. With --lave-matrix-dir it also requires the 34 columns to equal the
first 34 columns of LAVE's raw matrix (PQVE and LAVE share the same SRC-34 inputs).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from step4_build_src34_matrix import DATASETS, SPLITS, SRC34_NAMES, read_static, read_sup, sha


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sup-dir", type=Path, required=True)
    ap.add_argument("--metrics-dir", type=Path, required=True)
    ap.add_argument("--matrix-dir", type=Path, required=True, help="step 4 output")
    ap.add_argument("--lave-matrix-dir", type=Path, help="optional LAVE step 4 output for the cross-check")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    report = {"schema": "pqve_input_verification_v1", "datasets": {}, "checks": {}}
    manifest = json.loads((args.matrix_dir / "manifest.json").read_text(encoding="utf-8"))
    for ds in DATASETS:
        report["datasets"][ds] = {}
        for split in SPLITS:
            path = args.matrix_dir.resolve() / f"{ds}_{split}_pqve_34.npz"
            if manifest["files"][f"{ds}/{split}"]["sha256"] != sha(path):
                raise ValueError(f"{path} does not match its manifest hash")
            with np.load(path, allow_pickle=False) as z:
                ids, x = z["ids"].astype(str), np.asarray(z["X"], np.float64)
                names = z["feature_names"].astype(str).tolist()
            if x.shape != (len(ids), 34) or names != SRC34_NAMES or len(set(ids)) != len(ids) or not np.isfinite(x).all():
                raise ValueError(f"schema/ID/finiteness error in {path}")
            sup_ids, sup_x, _ = read_sup(args.sup_dir.resolve() / ds / f"sup_{split}.npz")
            static, _ = read_static(args.metrics_dir.resolve() / f"{ds}_{split}_static_metrics.csv", sup_ids)
            if list(sup_ids) != list(ids) or not np.array_equal(x, np.column_stack([sup_x, static])):
                raise ValueError(f"{ds}/{split}: matrix differs from the SUP + static sources")
            entry = {"rows": len(ids), "columns": 34, "matches_sources_exactly": True}
            if args.lave_matrix_dir:
                lave_path = args.lave_matrix_dir.resolve() / f"{ds}_{split}_lave_raw47.npz"
                with np.load(lave_path, allow_pickle=False) as z:
                    lids, lx = z["ids"].astype(str), np.asarray(z["X"], np.float64)
                if list(lids) != list(ids) or not np.array_equal(lx[:, :34], x):
                    raise ValueError(f"{ds}/{split}: differs from LAVE raw47[:, :34]")
                entry["equals_lave_raw47_first_34"] = True
            report["datasets"][ds][split] = entry
            print(f"{ds}/{split}: 34 columns reproduce SUP + static sources", flush=True)
    report["checks"] = {"all_matrices_have_34_columns": True, "no_llm_columns": True,
                        "lave_cross_check": bool(args.lave_matrix_dir)}
    args.output.resolve().parent.mkdir(parents=True, exist_ok=True)
    args.output.resolve().write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
