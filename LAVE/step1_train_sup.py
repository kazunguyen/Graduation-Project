"""Step 1: prepare the SUP inputs from the repo's GRACE data, then train the SUP views.

Part A (inputs, no training). From the repo's own pipeline outputs (README part I):
    GRACE/output/research_freeze_20261101/   frozen raw splits, row manifests, donor banks  (step 2)
    GRACE/output/local_full/{ds}/embedding_cache/{split}/   CodeT5 vectors.npy + manifest.json (step 4)
this script verifies that each frozen split has a CodeT5 cache with identical ordered IDs and
SHA-256(stripped code), converts the vectors to ID-aligned NPZ files, and writes a lock
(step6_lock.json) whose paths point at those repo files together with their SHA-256 hashes.
Everything is written to --prepared-root (default LAVE/input/sup_inputs); step 2 reads the same folder.

Part B (SUP columns). By default the locked H3-B export fits the SUP views (semantic LR, balanced LR,
MLP, lexical, numeric), fusion and gate on the frozen donor bank (the train rows with keep_in_bank=true,
the cleaned train set the GRACE arms retrieve from) with grouped OOF, and only the 8
SUP/gate columns are kept. Run it in WSL/Linux: there the fit reproduces the locked H3-B columns behind
the report bit for bit, while the same code and library versions on Windows give different columns
(the MLP differs by up to ~4 logits). With --locked-xpre <dir> the 8 columns are instead copied from
locked H3-B outputs ({ds}/xpre_{split}.npz) after checking that the IDs match the frozen splits.

CodeT5 itself is never run here and no CodeT5 vector is recomputed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
DATASETS = ("devign", "reveal")
SPLITS = ("train", "validation", "test")
MODEL = "Salesforce/codet5-base@02cd2d31bb7c6d0e4d91156167b2de044989c733"
POOLING, MAX_LENGTH, DIM = "masked_mean", 512, 768
LOCKED_XPRE = REPO / "LAVE" / "locked_h3b" / "donor_bank_fit"


def file_sha(path: Path) -> str:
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


def repo_path(target: Path) -> str:
    """Path stored in the lock, resolved later as REPO / path (absolute only if on another drive)."""
    try:
        return Path(os.path.relpath(target, REPO)).as_posix()
    except ValueError:
        return Path(target).resolve().as_posix()


def prepare_inputs(freeze: Path, emb: Path, prepared: Path) -> None:
    """Part A. Verify everything first, then write lock, NPZ vectors and the adapter manifest."""
    freeze, emb, prepared = freeze.resolve(), emb.resolve(), prepared.resolve()
    if prepared.exists():
        raise FileExistsError(f"prepared-inputs folder already exists, remove it or choose another: {prepared}")
    freeze_manifest = freeze / "freeze_manifest.json"
    if not freeze_manifest.is_file():
        raise FileNotFoundError(
            f"{freeze_manifest} not found. Produce/download the frozen data first (README part I, step 2 "
            f"and the Drive bundle) or pass --freeze-root.")

    datasets_lock, checked = {}, {}
    for ds in DATASETS:
        entry = {"raw": {}, "manifests": {}}
        for split in SPLITS:
            raw = freeze / ds / f"{split}_raw.jsonl"
            man = freeze / ds / f"{split}_manifest.jsonl"
            folder = emb / ds / "embedding_cache" / split
            for p in (raw, man, folder / "manifest.json", folder / "vectors.npy"):
                if not p.is_file():
                    raise FileNotFoundError(f"missing input: {p} (CodeT5 cache: README part I, step 4)")
            rows = frozen_rows(raw, ds, split)
            manifest_ids = [json.loads(l)["id"] for l in man.read_text(encoding="utf-8").splitlines() if l.strip()]
            if manifest_ids != [r["id"] for r in rows]:
                raise ValueError(f"{ds}/{split}: frozen raw and manifest IDs differ")
            meta = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            if (meta.get("model") != MODEL or meta.get("pooling") != POOLING or meta.get("max_length") != MAX_LENGTH
                    or meta.get("completed") != len(meta.get("rows", [])) or meta["rows"] != rows):
                raise ValueError(f"{ds}/{split}: CodeT5 cache identity differs from the frozen split "
                                 "(model/pooling/length, completed count, or ordered ID+code hash)")
            vectors = np.load(folder / "vectors.npy", mmap_mode="r")
            if vectors.shape != (len(rows), DIM) or vectors.dtype != np.float32 or not np.isfinite(vectors).all():
                raise ValueError(f"{ds}/{split}: bad vector matrix {vectors.shape} {vectors.dtype}")
            checked[ds, split] = (rows, vectors, folder)
            entry["raw"][split] = {"path": repo_path(raw), "sha256": file_sha(raw)}
            entry["manifests"][split] = {"path": repo_path(man), "sha256": file_sha(man)}
            print(f"PASS {ds}/{split}: {len(rows)} rows; cache identity matches the frozen split", flush=True)
        donors = freeze / ds / "donors.jsonl"
        if not donors.is_file():
            raise FileNotFoundError(donors)
        with donors.open(encoding="utf-8") as f:
            count = sum(1 for line in f if line.strip())
        entry["frozen_donor_bank"] = {"path": repo_path(donors), "sha256": file_sha(donors), "count": count}
        datasets_lock[ds] = entry

    anchor = prepared / "cache" / "anchor_npz"
    anchor.mkdir(parents=True)
    lock = {
        "schema": "lave_step6_input_lock_v1",
        "note": "Generated by LAVE/step1_train_sup.py from the repo's frozen data and CodeT5 cache. All paths are "
                "relative to the repository root. Not the pre-registered GRACE-summary step6_lock.json.",
        "protocol": {"codet5": {"model": MODEL, "pooling": POOLING, "max_length": MAX_LENGTH, "dimension": DIM}},
        "frozen_data": {"freeze_manifest": {"path": repo_path(freeze_manifest), "sha256": file_sha(freeze_manifest)},
                        "datasets": datasets_lock},
    }
    lock_file = prepared / "step6_lock.json"
    lock_file.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    exports = []
    for (ds, split), (rows, vectors, folder) in checked.items():
        target = anchor / ds / f"{split}.npz"
        target.parent.mkdir(parents=True, exist_ok=True)
        np.savez(target, ids=np.asarray([r["id"] for r in rows], dtype=np.str_), X=np.asarray(vectors))
        exports.append({"dataset": ds, "split": split, "path": target.relative_to(prepared).as_posix(),
                        "rows": len(rows), "shape": [len(rows), DIM],
                        "source_manifest": repo_path(folder / "manifest.json"),
                        "source_manifest_sha256": file_sha(folder / "manifest.json"),
                        "source_vectors": repo_path(folder / "vectors.npy"),
                        "source_vectors_sha256": file_sha(folder / "vectors.npy"),
                        "npz_sha256": file_sha(target)})
    (anchor / "adapter_manifest.json").write_text(json.dumps({
        "schema": "step6_locked_codet5_npz_adapter_v1",
        "lock_path": lock_file.relative_to(prepared).as_posix(), "lock_sha256": file_sha(lock_file),
        "encoder_rerun": False, "model": MODEL, "dimension": DIM, "exports": exports}, indent=2) + "\n",
        encoding="utf-8")
    print(f"SUP inputs ready: {prepared}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--freeze-root", type=Path, default=REPO / "GRACE" / "output" / "research_freeze_20261101",
                    help="frozen raw splits/manifests/donor banks (README part I, step 2)")
    ap.add_argument("--embedding-root", type=Path, default=REPO / "GRACE" / "output" / "local_full",
                    help="folder with {devign,reveal}/embedding_cache/{split}/ (README part I, step 4)")
    ap.add_argument("--prepared-root", type=Path, default=REPO / "LAVE" / "input" / "sup_inputs",
                    help="where the lock and NPZ vectors are written; must not exist; step 2 reads it too")
    ap.add_argument("--h3b-root", type=Path, default=Path(__file__).resolve().parent / "vendor" / "h3b")
    ap.add_argument("--output-root", type=Path, help="SUP outputs (required unless --prepare-only)")
    ap.add_argument("--seed-cache", type=Path,
                    help="Optional frozen H3-B fit/OOF cache; copied into output-root/cache before export")
    ap.add_argument("--locked-xpre", type=Path, nargs="?", const=LOCKED_XPRE, default=None,
                    help="copy the 8 SUP/gate columns from locked H3-B outputs ({ds}/xpre_{split}.npz) instead "
                         "of fitting; without a value LAVE/locked_h3b/ is used")
    ap.add_argument("--export-xpre", type=Path, help="after the refit, copy the H3-B outputs ({ds}/xpre_{split}.npz) "
                    "to this folder so that --locked-xpre can reuse them")
    ap.add_argument("--refit", action="store_true", help=argparse.SUPPRESS)  # default behaviour, kept for old commands
    ap.add_argument("--prepare-only", action="store_true",
                    help="only verify the data and write the prepared inputs; do not train")
    args = ap.parse_args()
    if not args.prepare_only and args.output_root is None:
        ap.error("--output-root is required unless --prepare-only")

    if not args.prepare_only:                       # fail early, before the (cheap) preparation work
        out = args.output_root.resolve()
        out.mkdir(parents=True, exist_ok=True)
        if any(out.iterdir()):
            raise FileExistsError(f"Step 1 output directory must be empty: {out}")
    prepare_inputs(args.freeze_root, args.embedding_root, args.prepared_root)
    if args.prepare_only:
        return

    if args.locked_xpre is None:
        work = out / ".h3b_internal"
        cache = work / "cache"
        if args.seed_cache:
            source = args.seed_cache.resolve()
            if not source.is_dir():
                raise FileNotFoundError(f"H3-B fit/OOF cache directory not found: {source}")
            cache.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, cache)
        exporter = Path(__file__).resolve().parent / "vendor" / "export_locked_h3b.py"
        command = [sys.executable, str(exporter), "--step6-root", str(args.prepared_root.resolve()),
                   "--data-root", str(REPO), "--h3b-root", str(args.h3b_root.resolve()), "--output-root", str(work)]
        subprocess.run(command, check=True)
        source_root, mode = work, "refit"
    else:
        source_root, mode = args.locked_xpre.resolve(), "locked_xpre"
        if not source_root.is_dir():
            raise FileNotFoundError(f"locked H3-B xpre folder not found: {source_root}")

    prepared = args.prepared_root.resolve()
    outputs = {}
    for dataset in DATASETS:
        source_dir = source_root / dataset
        if mode == "refit":
            training_manifest_path = source_dir / "h3b_export_manifest.json"
            provenance = {"h3b_export_manifest_sha256": file_sha(training_manifest_path),
                          "source_h3b_run_fingerprint": json.loads(
                              training_manifest_path.read_text(encoding="utf-8"))["run_fingerprint"]}
        else:
            provenance = {"locked_xpre_dir": source_dir.relative_to(REPO).as_posix()}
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
            with np.load(prepared / "cache" / "anchor_npz" / dataset / f"{split}.npz", allow_pickle=False) as z:
                frozen_ids = z["ids"].astype(str)
            if not np.array_equal(ids, frozen_ids):
                raise ValueError(f"{source_xpre}: IDs/order differ from the frozen {dataset}/{split} split")
            sup_x = full_x[:, :8]
            target = dataset_out / f"sup_{split}.npz"
            np.savez_compressed(target, ids=ids, X=sup_x, feature_names=names[:8])
            split_outputs[split] = {
                "path": target.name, "rows": len(ids), "columns": list(names[:8]),
                "sha256": file_sha(target), "source_xpre_sha256": file_sha(source_xpre),
            }
        (dataset_out / "step1_manifest.json").write_text(
            json.dumps({"schema": "lave_sup_outputs_v1", "dataset": dataset, "mode": mode,
                        "sup_columns": 8, "static_columns_emitted": 0,
                        "numeric_view_uses_static_metrics_internally": True,
                        **provenance, "splits": split_outputs}, indent=2) + "\n", encoding="utf-8")
        outputs[dataset] = split_outputs

    (out / "manifest.json").write_text(
        json.dumps({"schema": "lave_sup_outputs_v1", "mode": mode, "output_columns": 8,
                    "static_metric_columns_in_output": 0,
                    "static_metrics_are_an_internal_input_to_numeric_view": True,
                    "datasets": outputs}, indent=2) + "\n", encoding="utf-8")
    if mode == "refit":
        if args.export_xpre:
            for dataset in DATASETS:
                target = args.export_xpre.resolve() / dataset
                target.mkdir(parents=True, exist_ok=True)
                for split in ("validation", "test"):
                    shutil.copy2(work / dataset / f"xpre_{split}.npz", target / f"xpre_{split}.npz")
        shutil.rmtree(work)
    print(f"Step 1 complete ({mode}): wrote only 8 SUP/gate columns per split; static metrics are left to Step 2.")

if __name__ == "__main__":
    main()
