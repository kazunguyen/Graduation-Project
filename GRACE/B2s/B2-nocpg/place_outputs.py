"""Copy a B2-nocpg Kaggle output into the layout read by the RQ1 and LAVE scripts.

The downstream scripts (GRACE/benchmarking/compute_constant_nocpg.py, LAVE/step8_variant_common.py) read:

    GRACE/B2s/B2-nocpg/validation_outputs/<ds>/b2_nocpg_<ds>_validation/<ds>/validation/{records.jsonl,thresholds.json}
    GRACE/B2s/B2-nocpg/kaggle_test_output/<ds>/b2_nocpg_<ds>_test/<ds>/test/records.jsonl

This script copies records.jsonl and run_manifest.json from a downloaded Kaggle output
(<output>/seed_42/<ds>/<split>/) into that layout. For validation it also writes thresholds.json with the tau
locked by notebooks/03_lock_thresholds.py in GRACE/thresholds.json (key "<ds>|B2-nocpg|42").
The committed run is never overwritten unless --replace is given; the old folder is then moved aside.

Run from the repository root, after step 3 (validation) or step 4 (test):
    python GRACE/B2s/B2-nocpg/place_outputs.py --split validation
    python GRACE/B2s/B2-nocpg/place_outputs.py --split test
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GRACE = HERE.parents[1]
DATASETS = ("devign", "reveal")
SEED = 42


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def destination(dataset: str, split: str) -> Path:
    sub = "validation_outputs" if split == "validation" else "kaggle_test_output"
    return HERE / sub / dataset / f"b2_nocpg_{dataset}_{split}" / dataset / split


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--split", required=True, choices=("validation", "test"))
    ap.add_argument("--output", type=Path, help="downloaded Kaggle output (default GRACE/output/kaggle/B2-nocpg/<split>/output)")
    ap.add_argument("--thresholds", type=Path, default=GRACE / "thresholds.json")
    ap.add_argument("--replace", action="store_true", help="move the committed run aside and install the new one")
    a = ap.parse_args()
    source_root = a.output or GRACE / "output/kaggle/B2-nocpg" / a.split / "output"
    status = json.loads((source_root / "status.json").read_text(encoding="utf-8"))
    if status.get("state") != "complete":
        raise SystemExit(f"Kaggle output is not complete: {source_root / 'status.json'}")
    registry = json.loads(a.thresholds.read_text(encoding="utf-8"))["thresholds"] if a.split == "validation" else {}

    for ds in DATASETS:
        src = source_root / f"seed_{SEED}" / ds / a.split
        records, manifest = src / "records.jsonl", src / "run_manifest.json"
        rows = [json.loads(line) for line in records.read_text(encoding="utf-8").splitlines() if line.strip()]
        if not rows or any(r.get("arm") != "B2-nocpg" or r.get("dataset") != ds or r.get("split") != a.split
                           or r.get("valid") is not True for r in rows):
            raise SystemExit(f"{records}: rows must be valid B2-nocpg records of {ds}/{a.split}")
        if json.loads(manifest.read_text(encoding="utf-8")).get("records_sha256") != sha256(records):
            raise SystemExit(f"{records}: SHA-256 differs from run_manifest.json")

        dest = destination(ds, a.split)
        if dest.exists():
            if not a.replace:
                raise SystemExit(f"{dest} already holds the committed run; pass --replace to move it aside")
            aside = dest.parent / f"superseded_{time.strftime('%Y%m%dT%H%M%S')}"
            shutil.move(str(dest), str(aside))
            print(f"moved the previous run to {aside}")
        dest.mkdir(parents=True)
        shutil.copy2(records, dest / "records.jsonl")
        shutil.copy2(manifest, dest / "run_manifest.json")
        if a.split == "validation":
            name = f"{ds}|B2-nocpg|{SEED}"
            if name not in registry:
                raise SystemExit(f"{name} is not locked in {a.thresholds}; run notebooks/03_lock_thresholds.py first")
            tau = float(registry[name])
            lock = {"arm": "B2-nocpg", "dataset": ds, "split_used": "validation", "tau": tau,
                    "source": str(a.thresholds.relative_to(GRACE.parent)).replace("\\", "/"),
                    "validation_records_sha256": sha256(records)}
            (dest / "thresholds.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
        print(f"{ds}/{a.split}: {len(rows)} records -> {dest.relative_to(GRACE.parent)}")


if __name__ == "__main__":
    main()
