"""Run the locked H3-B fit/export, optionally seeding its validated fit cache."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--step6-root", type=Path, required=True,
                    help="Root with step6_lock.json and cache/anchor_npz")
    ap.add_argument("--h3b-root", type=Path,
                    default=Path(__file__).resolve().parent / "vendor" / "h3b")
    ap.add_argument("--output-root", type=Path, required=True)
    ap.add_argument("--seed-cache", type=Path,
                    help="Optional frozen H3-B fit/OOF cache; copied into output-root/cache before export")
    args = ap.parse_args()

    out = args.output_root.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise FileExistsError(f"Step 1 output directory must be empty: {out}")
    work = out / ".h3b_internal"
    cache = work / "cache"
    if args.seed_cache:
        source = args.seed_cache.resolve()
        if not source.is_dir():
            raise FileNotFoundError(f"H3-B fit/OOF cache directory not found: {source}")
        cache.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, cache)

    exporter = Path(__file__).resolve().parent / "vendor" / "export_locked_h3b.py"
    command = [sys.executable, str(exporter), "--step6-root", str(args.step6_root.resolve()),
               "--h3b-root", str(args.h3b_root.resolve()), "--output-root", str(work)]
    subprocess.run(command, check=True)

    def file_sha(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
        return h.hexdigest()

    outputs = {}
    for dataset in ("devign", "reveal"):
        source_dir = work / dataset
        training_manifest_path = source_dir / "h3b_export_manifest.json"
        training_manifest = json.loads(training_manifest_path.read_text(encoding="utf-8"))
        dataset_out = out / dataset
        dataset_out.mkdir(parents=True, exist_ok=True)
        split_outputs = {}
        for split in ("validation", "test"):
            source_xpre = source_dir / f"xpre_{split}.npz"
            with np.load(source_xpre, allow_pickle=False) as z:
                ids = z["ids"].astype(str)
                full_x = np.asarray(z["X"], dtype=np.float32)
                names = z["feature_names"].astype(str)
            if full_x.shape != (len(ids), 34) or len(names) != 34 or names[5] != "p_gate":
                raise ValueError(f"Unexpected H3-B schema in {source_xpre}")
            sup_x = full_x[:, :8]
            target = dataset_out / f"sup_{split}.npz"
            np.savez_compressed(target, ids=ids, X=sup_x, feature_names=names[:8])
            split_outputs[split] = {
                "path": target.name, "rows": len(ids), "columns": list(names[:8]),
                "sha256": file_sha(target), "source_xpre_sha256": file_sha(source_xpre),
                "source_h3b_run_fingerprint": training_manifest["run_fingerprint"],
            }
        (dataset_out / "step1_manifest.json").write_text(
            json.dumps({"schema": "lave_sup_outputs_v1", "dataset": dataset,
                        "sup_columns": 8, "static_columns_emitted": 0,
                        "numeric_view_uses_static_metrics_internally": True,
                        "h3b_export_manifest_sha256": file_sha(training_manifest_path),
                        "splits": split_outputs}, indent=2) + "\n", encoding="utf-8")
        outputs[dataset] = split_outputs

    (out / "manifest.json").write_text(
        json.dumps({"schema": "lave_sup_outputs_v1", "output_columns": 8,
                    "static_metric_columns_in_output": 0,
                    "static_metrics_are_an_internal_input_to_numeric_view": True,
                    "datasets": outputs}, indent=2) + "\n", encoding="utf-8")
    shutil.rmtree(work)
    print("Step 1 complete: wrote only 8 SUP/gate columns per split; static metrics are left to Step 2.")


if __name__ == "__main__":
    main()
