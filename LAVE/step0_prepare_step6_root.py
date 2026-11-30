"""Build the "Step 6" input root that LAVE steps 1-2 read, from the repo's own pipeline outputs.

"Step 6" is Step 6 of the pre-registered replication protocol (GRACE-summary): supervised
baselines (SUP-LR / SUP-MLP on frozen CodeT5 embeddings, SUP-METRIC on 26 static code metrics).
LAVE's SUP columns come from those views, so step 1 needs, under one root:

    <output-root>/STEP6_supervised_anchors/step6_lock.json
    <output-root>/STEP6_supervised_anchors/cache/anchor_npz/adapter_manifest.json
    <output-root>/STEP6_supervised_anchors/cache/anchor_npz/{devign,reveal}/{train,validation,test}.npz

This script creates exactly that, without running CodeT5 or fitting anything:

  * --freeze-root    GRACE/output/research_freeze_20261101        (README part I, step 2)
  * --embedding-root GRACE/output/local_full                      (README part I, step 4)

It checks that every frozen split has a CodeT5 cache with the same ordered IDs and
SHA-256(stripped function code), converts the cached vectors to ID-aligned NPZ files, and
writes a minimal lock with the hashes of the frozen raw/manifest/donor files. Pass
<output-root> as --summary-root to step 2 and <output-root>/STEP6_supervised_anchors as
--step6-root to step 1.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np

DATASETS = ("devign", "reveal")
SPLITS = ("train", "validation", "test")
MODEL = "Salesforce/codet5-base@02cd2d31bb7c6d0e4d91156167b2de044989c733"
POOLING, MAX_LENGTH, DIM = "masked_mean", 512, 768


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 23), b""):
            h.update(block)
    return h.hexdigest()


def frozen_rows(raw_path: Path, dataset: str, split: str) -> list[dict]:
    """ID + SHA-256 of the stripped function code, in file order (the cache's identity key)."""
    rows, seen = [], set()
    with raw_path.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            rid = str(r["id"])
            if r.get("dataset") != dataset or r.get("split") != split or rid in seen:
                raise ValueError(f"{raw_path}: dataset/split mismatch or duplicate ID {rid}")
            seen.add(rid)
            rows.append({"id": rid, "code_sha256": hashlib.sha256(str(r["func"]).strip().encode("utf-8")).hexdigest()})
    if not rows:
        raise ValueError(f"empty frozen split: {raw_path}")
    return rows


def lock_path_for(target: Path, summary_root: Path) -> str:
    """Path stored in the lock, resolved later as summary_root / path. Relative when possible."""
    try:
        return Path(os.path.relpath(target, summary_root)).as_posix()
    except ValueError:                                # different drive on Windows
        return target.resolve().as_posix()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--freeze-root", type=Path, required=True, help="research_freeze_20261101 folder")
    ap.add_argument("--embedding-root", type=Path, required=True,
                    help="folder holding {devign,reveal}/embedding_cache/{split}/ (vectors.npy + manifest.json)")
    ap.add_argument("--output-root", type=Path, required=True,
                    help="new root; receives STEP6_supervised_anchors/ (must not already exist)")
    args = ap.parse_args()
    freeze, emb, out = args.freeze_root.resolve(), args.embedding_root.resolve(), args.output_root.resolve()
    step6 = out / "STEP6_supervised_anchors"
    if step6.exists():
        raise FileExistsError(f"refusing to overwrite {step6}")
    freeze_manifest = freeze / "freeze_manifest.json"
    if not freeze_manifest.is_file():
        raise FileNotFoundError(freeze_manifest)

    # 1. Verify everything and collect hashes before writing anything.
    datasets_lock, checked = {}, {}
    for ds in DATASETS:
        entry = {"raw": {}, "manifests": {}}
        for split in SPLITS:
            raw = freeze / ds / f"{split}_raw.jsonl"
            man = freeze / ds / f"{split}_manifest.jsonl"
            for p in (raw, man):
                if not p.is_file():
                    raise FileNotFoundError(p)
            rows = frozen_rows(raw, ds, split)
            manifest_ids = [json.loads(l)["id"] for l in man.read_text(encoding="utf-8").splitlines() if l.strip()]
            if manifest_ids != [r["id"] for r in rows]:
                raise ValueError(f"{ds}/{split}: frozen raw and manifest IDs differ")
            folder = emb / ds / "embedding_cache" / split
            meta = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            if (meta.get("model") != MODEL or meta.get("pooling") != POOLING or meta.get("max_length") != MAX_LENGTH
                    or meta.get("completed") != len(meta.get("rows", [])) or meta["rows"] != rows):
                raise ValueError(f"{ds}/{split}: CodeT5 cache identity differs from the frozen split "
                                 "(model/pooling/length, completed count, or ordered ID+code hash)")
            vectors = np.load(folder / "vectors.npy", mmap_mode="r")
            if vectors.shape != (len(rows), DIM) or vectors.dtype != np.float32 or not np.isfinite(vectors).all():
                raise ValueError(f"{ds}/{split}: bad vector matrix {vectors.shape} {vectors.dtype}")
            checked[ds, split] = (rows, vectors, folder)
            entry["raw"][split] = {"path": lock_path_for(raw, out), "sha256": sha256(raw)}
            entry["manifests"][split] = {"path": lock_path_for(man, out), "sha256": sha256(man)}
            print(f"PASS {ds}/{split}: {len(rows)} rows; cache identity matches the frozen split", flush=True)
        donors = freeze / ds / "donors.jsonl"
        if not donors.is_file():
            raise FileNotFoundError(donors)
        with donors.open(encoding="utf-8") as f:
            count = sum(1 for line in f if line.strip())
        entry["frozen_donor_bank"] = {"path": lock_path_for(donors, out), "sha256": sha256(donors), "count": count}
        datasets_lock[ds] = entry

    # 2. Write lock, then NPZ adapters and the adapter manifest that points at the lock hash.
    anchor = step6 / "cache" / "anchor_npz"
    anchor.mkdir(parents=True)
    lock = {
        "schema": "lave_step6_input_lock_v1",
        "note": "Minimal lock generated by LAVE/step0_prepare_step6_root.py from the repo's frozen data and CodeT5 "
                "cache; not the pre-registered GRACE-summary step6_lock.json.",
        "protocol": {"codet5": {"model": MODEL, "pooling": POOLING, "max_length": MAX_LENGTH, "dimension": DIM}},
        "frozen_data": {"freeze_manifest": {"path": lock_path_for(freeze_manifest, out),
                                            "sha256": sha256(freeze_manifest)},
                        "datasets": datasets_lock},
    }
    lock_file = step6 / "step6_lock.json"
    lock_file.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    exports = []
    for (ds, split), (rows, vectors, folder) in checked.items():
        target = anchor / ds / f"{split}.npz"
        target.parent.mkdir(parents=True, exist_ok=True)
        np.savez(target, ids=np.asarray([r["id"] for r in rows], dtype=np.str_), X=np.asarray(vectors))
        exports.append({"dataset": ds, "split": split, "path": target.relative_to(out).as_posix(),
                        "rows": len(rows), "shape": [len(rows), DIM],
                        "source_manifest_sha256": sha256(folder / "manifest.json"),
                        "source_vectors_sha256": sha256(folder / "vectors.npy"),
                        "npz_sha256": sha256(target)})
        print(f"wrote {target}", flush=True)
    (anchor / "adapter_manifest.json").write_text(json.dumps({
        "schema": "step6_locked_codet5_npz_adapter_v1",
        "lock_path": lock_file.relative_to(out).as_posix(), "lock_sha256": sha256(lock_file),
        "encoder_rerun": False, "model": MODEL, "dimension": DIM, "exports": exports}, indent=2) + "\n",
        encoding="utf-8")
    print(f"Step 6 root ready: {step6}\n"
          f"  step 1: --step6-root {step6}\n  step 2: --summary-root {out}")


if __name__ == "__main__":
    sys.exit(main())
